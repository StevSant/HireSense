from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable, NoReturn

from hiresense.submission.domain.agent_action import (
    AgentAction,
    ClickAction,
    DoneAction,
    EscalateAction,
    FillFieldsAction,
    SubmitAction,
    UploadFileAction,
)
from hiresense.submission.domain.agent_context import AgentContext
from hiresense.submission.domain.answer_source import AnswerSource
from hiresense.submission.domain.attempt_already_finished import AttemptAlreadyFinished
from hiresense.submission.domain.attempt_changed_while_resuming import (
    AttemptChangedWhileResuming,
)
from hiresense.submission.domain.attempt_not_escalated import AttemptNotEscalated
from hiresense.submission.domain.attempt_not_found import AttemptNotFound
from hiresense.submission.domain.attempt_not_leased import AttemptNotLeased
from hiresense.submission.domain.escalation_drafts_key import ESCALATION_DRAFTS_KEY
from hiresense.submission.domain.escalation_options_key import ESCALATION_OPTIONS_KEY
from hiresense.submission.domain.malformed_agent_action_reason import (
    MALFORMED_AGENT_ACTION_REASON,
)
from hiresense.submission.domain.mechanical_event_kinds import MECHANICAL_EVENT_KINDS
from hiresense.submission.domain.page_observation import PageObservation
from hiresense.submission.domain.ports.answer_bank_port import AnswerBankPort
from hiresense.submission.domain.ports.submission_repository import SubmissionRepository
from hiresense.submission.domain.resubmit_confirmation_required import (
    ResubmitConfirmationRequired,
)
from hiresense.submission.domain.submission_attempt import SubmissionAttempt
from hiresense.submission.domain.submission_event import SubmissionEvent
from hiresense.submission.domain.submission_event_kind import SubmissionEventKind
from hiresense.submission.domain.submission_status import SubmissionStatus
from hiresense.submission.domain.submit_clicked_key import SUBMIT_CLICKED_KEY
from hiresense.submission.domain.submit_intent_key import SUBMIT_INTENT_KEY
from hiresense.submission.domain.unlabelled_fields_question import unlabelled_fields_question
from hiresense.submission.domain.unlabelled_fields_question_prefix import (
    UNLABELLED_FIELDS_QUESTION_PREFIX,
)

logger = logging.getLogger(__name__)

# Canonical keys whose values are personal data. Their values are recorded on
# the audit tape as a hash; free-text answers are recorded verbatim, because
# those are the sentences that went out under the candidate's name.
_PII_KEYS = frozenset(
    {
        "full_name",
        "first_name",
        "last_name",
        "preferred_name",
        "email",
        "phone",
        "location",
        "linkedin_url",
        "github_url",
        "portfolio_url",
    }
)


# Evidence key the server stamps on escalations reported by the runner itself
# (`complete(status=ESCALATED)`), as opposed to ones the form agent raised.
_ESCALATED_BY_KEY = "escalated_by"

# Statuses in which a runner holds the attempt under a lease.
_LEASED = frozenset({SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS})
_RUNNER = "runner"

# Markers describing the escalation being resumed; dropped on resume so a later
# escalation of the same attempt is not judged by a stale one. The submit
# checkpoint goes too: a confirmed re-submit starts a fresh run.
_ESCALATION_MARKERS = (
    SUBMIT_CLICKED_KEY,
    _ESCALATED_BY_KEY,
    SUBMIT_INTENT_KEY,
    ESCALATION_DRAFTS_KEY,
    ESCALATION_OPTIONS_KEY,
)

# Why the lease sweep escalated an attempt whose runner died after its submit
# checkpoint. The click may or may not have happened, and may or may not have
# reached the employer; only the employer's site can say.
_RUNNER_LOST_AFTER_SUBMIT_REASON = (
    "The runner stopped responding right before or after clicking submit on the "
    "employer's form, so the application may already have been sent. Check the "
    "employer's site before doing anything else: if it went through, mark the "
    "application applied; if not, apply manually or choose Don't apply. Resuming "
    "fills and submits the form again."
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _start_of_day(now: datetime) -> datetime:
    return datetime.combine(now.date(), time.min, tzinfo=timezone.utc)


def _redact(canonical_key: str | None, value: str) -> str:
    if canonical_key in _PII_KEYS:
        return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return value


class SubmissionService:
    """Owns the lifecycle of every submission attempt.

    All external side effects flow through here, which is what makes the
    outbound path bounded: the daily cap and the duplicate guard are enforced
    at enqueue time, and every agent decision is written to an append-only
    audit tape before it is acted on.
    """

    def __init__(
        self,
        repo: SubmissionRepository,
        agent: Any,
        answer_bank: AnswerBankPort,
        *,
        daily_cap: int,
        lease_seconds: int,
        max_attempts: int,
        clock: Callable[[], datetime] = _utcnow,
        notifier: Any | None = None,
        mechanical_event_retention_days: int = 0,
    ) -> None:
        self._repo = repo
        self._agent = agent
        self._bank = answer_bank
        self._daily_cap = daily_cap
        self._lease_seconds = lease_seconds
        self._max_attempts = max_attempts
        self._clock = clock
        self._notifier = notifier
        self._mechanical_event_retention_days = mechanical_event_retention_days

    # --- inbound -----------------------------------------------------------

    def enqueue(
        self,
        *,
        application_id: uuid.UUID,
        job_id: str,
        packet_id: uuid.UUID | None,
        channel: str,
        target_url: str,
    ) -> SubmissionAttempt | None:
        """Queue one application for submission.

        Returns None -- never raises -- when the daily cap is exhausted or the
        application already has a live attempt. Callers treat that as "not
        today", not as an error.
        """
        if self._daily_cap <= 0:
            logger.info("submission: daily cap is 0, refusing to enqueue %s", application_id)
            return None
        now = self._clock()
        if self._repo.count_created_since(_start_of_day(now)) >= self._daily_cap:
            logger.info("submission: daily cap %d reached, skipping %s", self._daily_cap, job_id)
            return None
        if self._repo.has_live_attempt(application_id):
            logger.info("submission: %s already has a live attempt, skipping", application_id)
            return None
        return self._repo.create(
            SubmissionAttempt(
                application_id=application_id,
                job_id=job_id,
                packet_id=packet_id,
                channel=channel,
                target_url=target_url,
            )
        )

    def lease(self, runner_id: str, capacity: int) -> list[SubmissionAttempt]:
        return self._repo.lease(
            runner_id=runner_id,
            capacity=capacity,
            lease_seconds=self._lease_seconds,
            now=self._clock(),
        )

    def heartbeat(
        self, attempt_id: uuid.UUID, *, lease_token: str | None
    ) -> SubmissionAttempt | None:
        """Extend the lease of an attempt the calling runner still holds.

        None when the attempt does not exist. Refused with AttemptNotLeased,
        changing nothing, when it is not claimed or in progress, or when
        `lease_token` is not the token of its current lease: a human resumed
        or abandoned it, or the sweep moved it (and maybe re-leased it to
        another runner), and the runner must stop rather than keep a lease
        alive on an attempt that is no longer its own.
        """
        renewed = self._repo.renew_lease(
            attempt_id,
            lease_token=lease_token,
            lease_expires_at=self._clock() + timedelta(seconds=self._lease_seconds),
        )
        if renewed is not None:
            return renewed
        if self._repo.get(attempt_id) is None:
            return None
        raise AttemptNotLeased(attempt_id)

    def record_submit_intent(
        self, attempt_id: uuid.UUID, *, selector: str, lease_token: str | None
    ) -> SubmissionAttempt:
        """The submit checkpoint: the runner is about to click a LIVE submit.

        Written before the click so the server knows about it even if the
        runner dies before `/complete`. From here on, an expired lease means
        "the application may have been sent", and the sweep escalates the
        attempt instead of re-queuing it (see `sweep_expired`). Also renews the
        lease, so the post-submit confirmation window is not mistaken for a
        dead runner.

        Refused with AttemptNotLeased when no live lease holds the attempt, or
        the live lease is not the caller's (`lease_token` mismatch): the runner
        must not click then. The check and the write are one atomic repository
        call, so a concurrent sweep cannot re-queue the attempt between them.
        """
        now = self._clock()
        attempt = self._repo.record_submit_intent(
            attempt_id,
            lease_token=lease_token,
            now=now,
            lease_expires_at=now + timedelta(seconds=self._lease_seconds),
        )
        if attempt is None:
            self._require(attempt_id)
            raise AttemptNotLeased(attempt_id)
        self._append(
            attempt_id,
            SubmissionEventKind.SUBMIT,
            {"checkpoint": SUBMIT_INTENT_KEY, "selector": selector, "dry_run": False},
        )
        return attempt

    # --- the agent loop ----------------------------------------------------

    async def observe(
        self,
        attempt_id: uuid.UUID,
        observation: PageObservation,
        context: AgentContext,
        *,
        lease_token: str | None,
    ) -> AgentAction:
        """Ask the agent for the next action and record it on the audit tape.

        Only for the runner that holds the attempt: claimed or in progress,
        under the lease `lease_token` names. Anything else -- a human resumed
        or abandoned it, it escalated, or the sweep moved it and maybe
        re-leased it to another runner -- is refused with AttemptNotLeased and
        left untouched, and the runner must stop. The lease is checked again
        after the agent answers, because the LLM call is the long window in
        which a human can act: an escalation is written only if the attempt is
        still the caller's, and any other action is withheld from a runner that
        no longer holds the attempt. The tape still records what the agent
        decided.
        """
        attempt = await asyncio.to_thread(self._repo.get, attempt_id)
        if attempt is None:
            raise AttemptNotFound(attempt_id)
        if not self._holds(attempt, lease_token):
            raise AttemptNotLeased(attempt_id)

        if attempt.status is SubmissionStatus.CLAIMED:
            attempt = await self._write_if_leased(
                attempt.model_copy(update={"status": SubmissionStatus.IN_PROGRESS}), lease_token
            )

        action = await self._next_action(attempt_id, observation, context)
        await asyncio.to_thread(self._record, attempt_id, action)

        if isinstance(action, EscalateAction):
            escalated = await self._write_if_leased(
                attempt.model_copy(
                    update={
                        "status": SubmissionStatus.ESCALATED,
                        "escalation_reason": action.reason,
                        "escalated_fields": self._questions(
                            action.fields, observation, reason=action.reason
                        ),
                        "evidence": {
                            **attempt.evidence,
                            **self._review_help(action, observation),
                        },
                        "finished_at": self._clock(),
                        "lease_expires_at": None,
                        "lease_token": None,
                    }
                ),
                lease_token,
            )
            await self._notify_escalations([escalated])
            return action

        current = await asyncio.to_thread(self._repo.get, attempt_id)
        if current is None or not self._holds(current, lease_token):
            raise AttemptNotLeased(attempt_id)
        return action

    async def _next_action(
        self, attempt_id: uuid.UUID, observation: PageObservation, context: AgentContext
    ) -> AgentAction:
        """The agent's next action, or an escalation when it could not build one.

        A malformed action (a pydantic `ValidationError` is a `ValueError`) is
        not a missing attempt: it used to surface as a 404, the runner stopped
        silently and the attempt sat in progress until the lease sweep handed
        it to the next runner -- which hit the same page and the same failure.
        It escalates to a human instead (#277). The error stays in the server
        log; the reason the human sees is generic, because the error can quote
        model output carrying the candidate's data.
        """
        try:
            return await self._agent.next_action(observation=observation, context=context)
        except ValueError:
            logger.exception(
                "submission: the form agent produced an unusable action for %s; escalating",
                attempt_id,
            )
            return EscalateAction(reason=MALFORMED_AGENT_ACTION_REASON, fields=[])

    @staticmethod
    def _holds(attempt: SubmissionAttempt, lease_token: str | None) -> bool:
        """True when `lease_token` names the attempt's current, live lease.

        A missing token never matches: a call that cannot prove which lease it
        acts under is refused, not trusted (#277).
        """
        return (
            attempt.status in _LEASED and bool(lease_token) and attempt.lease_token == lease_token
        )

    async def _write_if_leased(
        self, attempt: SubmissionAttempt, lease_token: str | None
    ) -> SubmissionAttempt:
        """Write an observe-time transition only while the calling runner
        still holds the attempt; AttemptNotLeased (nothing written) otherwise."""
        if attempt.id is None:  # pragma: no cover - persisted rows always have one
            raise ValueError("Submission attempt has no id")
        if not lease_token:
            raise AttemptNotLeased(attempt.id)
        written = await asyncio.to_thread(
            self._repo.update_if_status, attempt, allowed=_LEASED, lease_token=lease_token
        )
        if written is None:
            raise AttemptNotLeased(attempt.id)
        return written

    @staticmethod
    def _questions(
        fields: list[str], observation: PageObservation | None, *, reason: str
    ) -> list[str]:
        """The questions a human must answer, never the selectors behind them.

        The form agent names the fields it could not answer by selector. The
        review queue shows `escalated_fields` as questions and `resume` writes
        the human's replies to the screening-answer bank keyed by them, so a
        selector here would land in the bank as a "question" no form ever asks.
        Each observed selector is replaced by that field's label; one with no
        label has no question to key an answer on and is dropped (the reason
        and the audit tape still name it). Entries that are not observed
        selectors are already questions and are kept.

        When the agent named fields but every one was unlabelled, nothing
        survives, and an escalation with no question lets resume go through
        without a human answering anything -- only for the agent to escalate
        again. One placeholder question quoting the reason is kept instead
        (`unlabelled_fields_question`); `resume` never writes its reply to the
        answer bank.
        """
        labels = {f.selector: f.label for f in observation.fields} if observation else {}
        questions: list[str] = []
        for field in fields:
            question = " ".join(labels.get(field, field).split())
            if question and question not in questions:
                questions.append(question)
        if fields and not questions:
            return [unlabelled_fields_question(reason)]
        return questions

    @staticmethod
    def _review_help(action: EscalateAction, observation: PageObservation | None) -> dict[str, Any]:
        """Drafts and dropdown options for the review queue, keyed by question."""
        drafts: dict[str, str] = {}
        options: dict[str, list[str]] = {}
        for field in observation.fields if observation else []:
            question = " ".join(field.label.split())
            if field.selector not in action.fields or not question:
                continue
            if field.selector in action.drafts:
                drafts[question] = action.drafts[field.selector]
            if field.options:
                options[question] = list(field.options)
        found = {ESCALATION_DRAFTS_KEY: drafts, ESCALATION_OPTIONS_KEY: options}
        return {key: value for key, value in found.items() if value}

    def _record(self, attempt_id: uuid.UUID, action: AgentAction) -> None:
        kind, payload = self._describe(action)
        self._append(attempt_id, kind, payload)

    def _append(
        self, attempt_id: uuid.UUID, kind: SubmissionEventKind, payload: dict[str, Any]
    ) -> None:
        self._repo.append_event(
            SubmissionEvent(
                attempt_id=attempt_id,
                seq=self._repo.next_seq(attempt_id),
                kind=kind,
                payload=payload,
            )
        )

    @staticmethod
    def _describe(action: AgentAction) -> tuple[SubmissionEventKind, dict[str, Any]]:
        if isinstance(action, FillFieldsAction):
            return SubmissionEventKind.FILL, {
                "fills": [
                    {
                        "selector": f.selector,
                        "canonical_key": f.canonical_key,
                        "value": _redact(f.canonical_key, f.value),
                        "confidence": f.confidence,
                        "source": f.source.value,
                        "rationale": f.rationale,
                        "generated": f.source is AnswerSource.LLM,
                    }
                    for f in action.fills
                ]
            }
        if isinstance(action, EscalateAction):
            return SubmissionEventKind.ESCALATE, {
                "reason": action.reason,
                "fields": list(action.fields),
            }
        if isinstance(action, SubmitAction):
            return SubmissionEventKind.SUBMIT, {
                "selector": action.selector,
                "dry_run": action.dry_run,
            }
        if isinstance(action, UploadFileAction):
            return SubmissionEventKind.UPLOAD, {
                "selector": action.selector,
                "artifact": action.artifact,
            }
        if isinstance(action, ClickAction):
            # Its own kind, not NAVIGATE: a click can be evidence (ticking a
            # consent checkbox), and the retention sweep prunes NAVIGATE.
            return SubmissionEventKind.CLICK, action.model_dump(mode="json")
        if isinstance(action, DoneAction):
            return SubmissionEventKind.DONE, action.model_dump(mode="json")
        return SubmissionEventKind.NAVIGATE, action.model_dump(mode="json")

    # --- terminal transitions ---------------------------------------------

    def complete(
        self,
        attempt_id: uuid.UUID,
        *,
        status: SubmissionStatus,
        evidence: dict[str, Any] | None = None,
        lease_token: str | None,
    ) -> SubmissionAttempt:
        """Record the outcome the runner holding the attempt reports.

        Lands only while that runner still holds it: claimed or in progress
        under the lease `lease_token` names, checked and written in one locked
        read (`update_if_status`). Otherwise -- a human abandoned or resumed
        it, the sweep moved it and maybe re-leased it to another runner -- the
        outcome is dropped with AttemptNotLeased and a warning in the log, so a
        stale report can neither overwrite a human's decision nor the run of
        the runner that holds the attempt now (#277).
        """
        attempt = self._require(attempt_id)
        if not self._holds(attempt, lease_token):
            self._drop_stale_outcome(attempt_id, status)
        evidence = dict(evidence or {})
        checkpoint = attempt.evidence.get(SUBMIT_INTENT_KEY)
        if checkpoint:
            # Keep the checkpoint on the record, and never let an outcome other
            # than "submitted" drop the fact that a live click was attempted:
            # the resume guard must still see it.
            evidence[SUBMIT_INTENT_KEY] = checkpoint
            if status is not SubmissionStatus.SUBMITTED:
                evidence[SUBMIT_CLICKED_KEY] = True
        update: dict[str, Any] = {
            "status": status,
            "evidence": evidence,
            "finished_at": self._clock(),
            "lease_expires_at": None,
            "lease_token": None,
        }
        escalation: EscalateAction | None = None
        if status is SubmissionStatus.ESCALATED:
            # The runner escalates on its own when it cannot prove a selector
            # still points at the field it observed, or cannot confirm a live
            # submit landed. Surface its reason the same way a server-side
            # escalation is surfaced -- in the review queue and on the audit
            # tape -- rather than leaving an unexplained row.
            fields = evidence.get("fields")
            escalation = EscalateAction(
                reason=str(evidence.get("reason") or "The runner escalated this attempt"),
                fields=[str(f) for f in fields] if isinstance(fields, list) else [],
            )
            evidence[_ESCALATED_BY_KEY] = _RUNNER
            update["escalation_reason"] = escalation.reason
            # The runner's "fields" are CSS selectors, not questions. Listing
            # them as escalated fields would show `button:nth-of-type(1)` as a
            # question in the review queue and write the human's reply to the
            # answer bank keyed by that selector. The selector stays on the
            # audit tape and in the evidence.
            update["escalated_fields"] = []
        completed = self._repo.update_if_status(
            attempt.model_copy(update=update), allowed=_LEASED, lease_token=lease_token
        )
        if completed is None:
            self._drop_stale_outcome(attempt_id, status)
        if escalation is not None:
            # On the tape only once the escalation landed: a dropped report
            # changed nothing, so there is no decision to record.
            self._record(attempt_id, escalation)
        self._prune_mechanical_events()
        return completed

    @staticmethod
    def _drop_stale_outcome(attempt_id: uuid.UUID, status: SubmissionStatus) -> NoReturn:
        logger.warning(
            "submission: dropped a %s report for %s from a runner that no longer holds it",
            status.value,
            attempt_id,
        )
        raise AttemptNotLeased(attempt_id)

    async def report_outcome(
        self,
        attempt_id: uuid.UUID,
        *,
        status: SubmissionStatus,
        evidence: dict[str, Any] | None = None,
        lease_token: str | None,
    ) -> SubmissionAttempt:
        """The runner's `/complete`: `complete`, then notify on an escalation.

        `complete` stays synchronous for its callers; the notifier is async, so
        the runner-facing entry point is this one. A runner escalation (target
        mismatch, unconfirmed submit) needs a human exactly like one the form
        agent raises, so it pings the candidate the same way.
        """
        completed = await asyncio.to_thread(
            self.complete, attempt_id, status=status, evidence=evidence, lease_token=lease_token
        )
        if completed.status is SubmissionStatus.ESCALATED:
            await self._notify_escalations([completed])
        return completed

    def _prune_mechanical_events(self) -> int:
        """Opt-in: drop old navigate steps from the audit tape.

        Runs once per finished attempt, so its frequency is bounded by the
        daily cap. Off (0) by default -- the tape is kept forever unless the
        operator chooses otherwise -- and it never deletes a decision entry,
        because the allow-list in MECHANICAL_EVENT_KINDS excludes them.
        A failed prune is logged and swallowed: housekeeping must never turn a
        completed submission into an error.
        """
        if self._mechanical_event_retention_days <= 0:
            return 0
        cutoff = self._clock() - timedelta(days=self._mechanical_event_retention_days)
        try:
            return self._repo.prune_events_older_than(cutoff, MECHANICAL_EVENT_KINDS)
        except Exception:  # noqa: BLE001 - housekeeping is best-effort
            logger.exception("submission: mechanical event prune failed (non-fatal)")
            return 0

    async def resume(
        self,
        attempt_id: uuid.UUID,
        answers: dict[str, str],
        *,
        confirm_resubmit: bool = False,
    ) -> SubmissionAttempt:
        """Take the human's answers, teach them to the answer bank, re-queue.

        The write-back is the point: the same question must not escalate twice.
        It is skipped for runner-reported escalations, which ask no question,
        and for the unlabelled-fields placeholder, which is not a question any
        form asks (see `unlabelled_fields_question`).

        Only an escalated attempt can be resumed (AttemptNotEscalated
        otherwise): on a claimed or in-progress one, re-queuing would wipe the
        submit checkpoint while its runner may still click.

        An attempt that escalated after a live submit click -- or after its
        runner recorded the submit checkpoint, which means the click may have
        happened -- may already be with the employer, and re-queuing it fills
        and submits the form again. That is refused with
        ResubmitConfirmationRequired unless `confirm_resubmit` says a human
        checked and wants it sent again.

        The decision and the re-queue are not split across a stale read: the
        write is a compare-and-set on the status and the evidence the guards
        were evaluated on (see `_requeue`).
        """
        attempt = self._require(attempt_id)
        self._check_resumable(attempt_id, attempt, confirm_resubmit=confirm_resubmit)
        if attempt.evidence.get(_ESCALATED_BY_KEY) == _RUNNER:
            pairs: list[tuple[str, str]] = []
        else:
            pairs = [
                (q, a)
                for q, a in answers.items()
                if a and a.strip() and not q.startswith(UNLABELLED_FIELDS_QUESTION_PREFIX)
            ]
        if pairs:
            try:
                await self._bank.remember(pairs)
            except Exception:  # noqa: BLE001 - a failed write-back must not block the retry
                logger.exception("submission: could not persist resumed answers")
        return self._requeue(attempt_id, attempt, confirm_resubmit=confirm_resubmit)

    @staticmethod
    def _check_resumable(
        attempt_id: uuid.UUID, attempt: SubmissionAttempt, *, confirm_resubmit: bool
    ) -> None:
        if attempt.status is not SubmissionStatus.ESCALATED:
            raise AttemptNotEscalated(attempt_id, attempt.status)
        if attempt.may_have_been_submitted and not confirm_resubmit:
            raise ResubmitConfirmationRequired(attempt_id)

    def _requeue(
        self, attempt_id: uuid.UUID, attempt: SubmissionAttempt, *, confirm_resubmit: bool
    ) -> SubmissionAttempt:
        """Put an escalated attempt back in the queue, atomically.

        One locked read-check-write: it lands only if the row is still
        escalated with exactly the evidence the resume guards were checked
        on. If the row moved (a human abandoned or resumed it, a late runner
        report changed its evidence), the guards are re-run on the fresh row
        and the write is retried once. A row that newly says the form may
        have been submitted is refused even with `confirm_resubmit`: the
        human confirmed without knowing that. A row that is still escalated
        but changed again after the retry is refused with
        AttemptChangedWhileResuming: nothing was re-queued, and the human
        should refresh and resume again.
        """
        for _ in range(2):
            written = self._repo.update_if_status(
                self._requeued(attempt),
                allowed=frozenset({SubmissionStatus.ESCALATED}),
                expected_evidence=attempt.evidence,
            )
            if written is not None:
                return written
            seen = attempt
            attempt = self._require(attempt_id)
            self._check_resumable(attempt_id, attempt, confirm_resubmit=confirm_resubmit)
            if attempt.may_have_been_submitted and not seen.may_have_been_submitted:
                raise ResubmitConfirmationRequired(attempt_id)
        raise AttemptChangedWhileResuming(attempt_id)

    @staticmethod
    def _requeued(attempt: SubmissionAttempt) -> SubmissionAttempt:
        return attempt.model_copy(
            update={
                "status": SubmissionStatus.QUEUED,
                "escalation_reason": None,
                "escalated_fields": [],
                "evidence": {
                    k: v for k, v in attempt.evidence.items() if k not in _ESCALATION_MARKERS
                },
                "runner_id": None,
                "claimed_at": None,
                "lease_expires_at": None,
                "lease_token": None,
                "finished_at": None,
            }
        )

    def abandon(self, attempt_id: uuid.UUID) -> SubmissionAttempt:
        """A human's "don't apply": stop the attempt for good.

        One conditional write (`mark_abandoned`): it lands only on an attempt
        that has not finished, and touches only the status, the finish time
        and the lease, so it can neither turn a `submitted` attempt into
        `abandoned` nor wipe evidence -- such as the submit checkpoint -- a
        runner wrote after an earlier read. Ending the lease also fences the
        runner out: its next call gets 409 and it stops (#277).

        AttemptAlreadyFinished when the attempt is submitted, failed or
        already abandoned.
        """
        abandoned = self._repo.mark_abandoned(attempt_id, now=self._clock())
        if abandoned is not None:
            return abandoned
        raise AttemptAlreadyFinished(attempt_id, self._require(attempt_id).status)

    async def sweep_expired(self) -> int:
        """Reclaim the leases of runners that stopped responding.

        An attempt whose runner recorded the submit checkpoint is ESCALATED, not
        re-queued: the click may already have reached the employer, and a second
        runner would submit the application again. It carries
        `submit_clicked: true`, so `resume` refuses it without confirmation, and
        it notifies the candidate like any other escalation. Every other expired
        lease returns to the queue (or fails once its retries are spent).

        Returns how many leases were reclaimed.
        """
        escalated, requeued = await asyncio.to_thread(self._sweep)
        await self._notify_escalations(escalated)
        return len(escalated) + requeued

    def _sweep(self) -> tuple[list[SubmissionAttempt], int]:
        now = self._clock()
        escalated = self._repo.escalate_expired_submits(
            now, reason=_RUNNER_LOST_AFTER_SUBMIT_REASON
        )
        for attempt in escalated:
            if attempt.id is None:  # pragma: no cover - persisted rows always have one
                continue
            self._record(attempt.id, EscalateAction(reason=_RUNNER_LOST_AFTER_SUBMIT_REASON))
            logger.warning(
                "submission: runner lost after the submit checkpoint of %s; escalated",
                attempt.id,
            )
        # The repository also refuses to re-queue a checkpointed attempt, so an
        # attempt whose lease expired between these two calls is left for the
        # next sweep rather than handed to another runner.
        requeued = self._repo.expire_leases(now, self._max_attempts)
        return escalated, requeued

    async def _notify_escalations(self, attempts: list[SubmissionAttempt]) -> None:
        """Tell the candidate a human is needed. Best-effort, never raises."""
        if not attempts or self._notifier is None:
            return
        try:
            await self._notifier.notify_submission_escalations(attempts)
        except Exception:  # noqa: BLE001 - notification is best-effort
            logger.exception("submission: escalation notification failed")

    def _require(self, attempt_id: uuid.UUID) -> SubmissionAttempt:
        attempt = self._repo.get(attempt_id)
        if attempt is None:
            raise AttemptNotFound(attempt_id)
        return attempt
