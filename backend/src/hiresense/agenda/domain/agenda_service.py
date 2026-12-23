from __future__ import annotations

import uuid as uuid_mod
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from hiresense.agenda.domain.agenda import Agenda
from hiresense.agenda.domain.agenda_item import AgendaItem
from hiresense.agenda.domain.agenda_item_kind import AgendaItemKind
from hiresense.agenda.domain.agenda_policy import AgendaPolicy
from hiresense.agenda.domain.agenda_priority import AgendaPriority
from hiresense.agenda.domain.agenda_snooze import AgendaSnooze
from hiresense.agenda.domain.interview_outcome import InterviewOutcome
from hiresense.agenda.domain.interview_round import InterviewRound
from hiresense.agenda.domain.pipeline_snapshot import PipelineSnapshot
from hiresense.agenda.domain.setup_step import SetupStep
from hiresense.outreach.domain import OutreachEvent, OutreachEventKind
from hiresense.shared.kernel import as_utc
from hiresense.tracking.domain.models import ApplicationStatus, TrackedApplication

if TYPE_CHECKING:
    from hiresense.agenda.ports import AgendaSnoozeRepositoryPort, InterviewRoundRepositoryPort

_PRIORITY_ORDER = {
    AgendaPriority.URGENT: 0,
    AgendaPriority.NORMAL: 1,
    AgendaPriority.LOW: 2,
}
_CLOSED_STATUSES = {ApplicationStatus.ACCEPTED.value, ApplicationStatus.REJECTED.value}
_URGENT_WINDOW = timedelta(hours=48)


def _latest(*moments: datetime | None) -> datetime | None:
    known = [m for m in (as_utc(moment) for moment in moments) if m is not None]
    return max(known) if known else None


def _days(count: int) -> str:
    return "1 day" if count == 1 else f"{count} days"


class AgendaService:
    """Derives "what should I do today" from the state other modules own.

    Nothing here is stored except snoozes, so the agenda can never disagree
    with the pipeline it describes.
    """

    def __init__(
        self,
        *,
        tracking_service: Any,
        status_history: Any,
        outreach_repo: Any,
        rounds: InterviewRoundRepositoryPort,
        snoozes: AgendaSnoozeRepositoryPort,
        policy: AgendaPolicy,
        jobs_by_id: Callable[[list[str]], dict[str, Any]],
        count_pending_signals: Callable[[], int],
        has_profile: Callable[[], bool],
        has_jobs: Callable[[], bool],
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._tracking = tracking_service
        self._history = status_history
        self._outreach = outreach_repo
        self._rounds = rounds
        self._snoozes = snoozes
        self._policy = policy
        self._jobs_by_id = jobs_by_id
        self._count_pending_signals = count_pending_signals
        self._has_profile = has_profile
        self._has_jobs = has_jobs
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def build(self) -> Agenda:
        now = self._clock()
        applications: list[TrackedApplication] = self._tracking.list()
        return Agenda(
            generated_at=now,
            items=self._items(applications, now),
            pipeline=self._pipeline(applications, now),
            pending_inbox_signals=self._count_pending_signals(),
            setup=[
                SetupStep(key="profile", done=self._has_profile()),
                SetupStep(key="jobs", done=self._has_jobs()),
                SetupStep(key="application", done=bool(applications)),
            ],
        )

    def snooze(self, application_id: uuid_mod.UUID, kind: AgendaItemKind, days: int) -> None:
        self._tracking.get(application_id)  # NotFoundError -> 404 when missing
        self._snoozes.upsert(
            AgendaSnooze(
                application_id=application_id,
                kind=kind,
                until=self._clock() + timedelta(days=days),
            )
        )

    # ------------------------------------------------------------------

    def _items(self, applications: list[TrackedApplication], now: datetime) -> list[AgendaItem]:
        rounds: dict[uuid_mod.UUID, list[InterviewRound]] = defaultdict(list)
        for interview in self._rounds.list_all():
            rounds[interview.application_id].append(interview)
        changed_at: dict[uuid_mod.UUID, datetime] = {}
        for transition in self._history.list_history():
            moment = _latest(changed_at.get(transition.application_id), transition.changed_at)
            if moment is not None:
                changed_at[transition.application_id] = moment
        outreach = {
            event.application_id: event for event in self._outreach.latest_per_application()
        }
        replied_at = {
            event.application_id: event.created_at
            for event in self._outreach.latest_per_application(OutreachEventKind.REPLIED)
        }
        saved_job_ids = [
            str(app.job_id)
            for app in applications
            if app.job_id is not None and app.status == ApplicationStatus.SAVED.value
        ]
        jobs = self._jobs_by_id(saved_job_ids) if saved_job_ids else {}
        snoozed = {(s.application_id, s.kind) for s in self._snoozes.list_active(now)}

        items: list[AgendaItem] = []
        for app in applications:
            if app.id is None or app.status in _CLOSED_STATUSES:
                continue
            app_rounds = rounds.get(app.id, [])
            items.extend(self._interview_items(app, app_rounds, now))
            if app.status == ApplicationStatus.OFFERED.value:
                items.append(self._offer_item(app, changed_at.get(app.id) or now))
            elif app.status == ApplicationStatus.SAVED.value:
                item = self._saved_item(app, jobs.get(str(app.job_id)), now)
                if item is not None:
                    items.append(item)
            else:
                item = self._waiting_item(
                    app,
                    app_rounds,
                    changed_at.get(app.id),
                    outreach.get(app.id),
                    replied_at.get(app.id),
                    now,
                )
                if item is not None:
                    items.append(item)

        visible = [i for i in items if (i.application_id, i.kind) not in snoozed]
        visible.sort(key=lambda i: (_PRIORITY_ORDER[i.priority], i.since))
        return visible

    def _interview_items(
        self, app: TrackedApplication, rounds: list[InterviewRound], now: datetime
    ) -> list[AgendaItem]:
        items: list[AgendaItem] = []
        horizon = now + timedelta(days=self._policy.interview_horizon_days)
        for interview in rounds:
            if interview.outcome is not InterviewOutcome.PENDING:
                continue
            label = interview.kind.value.replace("_", " ")
            if interview.ends_at < now:
                items.append(
                    self._item(
                        app,
                        AgendaItemKind.INTERVIEW_DEBRIEF,
                        AgendaPriority.URGENT,
                        f"Your {label} round is done — send a thank-you note and record how it went",
                        interview.scheduled_at,
                        interview_id=interview.id,
                    )
                )
            elif interview.scheduled_at <= horizon:
                soon = interview.scheduled_at - now <= _URGENT_WINDOW
                items.append(
                    self._item(
                        app,
                        AgendaItemKind.INTERVIEW_UPCOMING,
                        AgendaPriority.URGENT if soon else AgendaPriority.NORMAL,
                        f"Prepare for your {label} round",
                        interview.scheduled_at,
                        interview_id=interview.id,
                    )
                )
        return items

    def _offer_item(self, app: TrackedApplication, since: datetime) -> AgendaItem:
        return self._item(
            app,
            AgendaItemKind.OFFER_DECISION,
            AgendaPriority.URGENT,
            "You have an offer — negotiate, accept or decline it",
            since,
        )

    def _saved_item(self, app: TrackedApplication, job: Any, now: datetime) -> AgendaItem | None:
        saved_at = as_utc(app.created_at) or now
        if job is not None and getattr(job, "status", "open") == "closed":
            return self._item(
                app,
                AgendaItemKind.POSTING_CLOSED,
                AgendaPriority.LOW,
                "This posting closed before you applied — remove it to keep your list clean",
                saved_at,
            )
        waited = (now - saved_at).days
        if waited < self._policy.apply_after_days:
            return None
        reason = f"Saved {_days(waited)} ago — apply while it is still fresh"
        posted_at = as_utc(getattr(job, "posted_date", None) or app.posted_date)
        if posted_at is not None:
            age = (now - posted_at).days
            if age >= self._policy.stale_posting_days:
                reason = (
                    f"Posted {_days(age)} ago — check it is still on the company's "
                    "own careers page before spending time on it"
                )
        return self._item(
            app, AgendaItemKind.APPLY, AgendaPriority.NORMAL, reason, saved_at, url=app.url
        )

    def _waiting_item(
        self,
        app: TrackedApplication,
        rounds: list[InterviewRound],
        status_changed_at: datetime | None,
        last_outreach: OutreachEvent | None,
        replied_at: datetime | None,
        now: datetime,
    ) -> AgendaItem | None:
        """Applied / interviewing and possibly waiting on the employer."""
        if any(r.outcome is InterviewOutcome.PENDING for r in rounds):
            return None  # a round is booked or needs a debrief; nothing to chase
        past_rounds = [r.scheduled_at for r in rounds if r.scheduled_at <= now]
        # The employer's silence: our own messages do not reset it.
        quiet_since = _latest(app.applied_at, status_changed_at, replied_at, *past_rounds) or now
        quiet_days = (now - quiet_since).days
        if quiet_days >= self._policy.no_response_days:
            return self._item(
                app,
                AgendaItemKind.NO_RESPONSE,
                AgendaPriority.LOW,
                f"No response for {_days(quiet_days)} — probably not moving forward; "
                "close it or try one last contact",
                quiet_since,
            )
        contacted_at = last_outreach.created_at if last_outreach is not None else None
        last_touch = _latest(quiet_since, contacted_at) or now
        already_followed_up = (
            last_outreach is not None and last_outreach.kind is OutreachEventKind.FOLLOWED_UP
        )
        cadence = self._policy.followup_days * (2 if already_followed_up else 1)
        silent_days = (now - last_touch).days
        if silent_days < cadence:
            return None
        verb = (
            "applied" if app.status == ApplicationStatus.APPLIED.value else "last heard from them"
        )
        reason = (
            f"No answer {_days(silent_days)} after your last follow-up — try once more"
            if already_followed_up
            else f"You {verb} {_days(silent_days)} ago — send a short follow-up"
        )
        return self._item(app, AgendaItemKind.FOLLOW_UP, AgendaPriority.NORMAL, reason, last_touch)

    def _pipeline(self, applications: list[TrackedApplication], now: datetime) -> PipelineSnapshot:
        week_ago = now - timedelta(days=7)
        applied = [as_utc(app.applied_at) for app in applications]
        statuses = [app.status for app in applications]
        return PipelineSnapshot(
            applied_last_7_days=sum(1 for moment in applied if moment and moment >= week_ago),
            weekly_goal=self._policy.weekly_goal,
            active=sum(
                1
                for status in statuses
                if status not in _CLOSED_STATUSES and status != ApplicationStatus.SAVED.value
            ),
            interviewing=statuses.count(ApplicationStatus.INTERVIEWING.value),
            offers=statuses.count(ApplicationStatus.OFFERED.value),
        )

    @staticmethod
    def _item(
        app: TrackedApplication,
        kind: AgendaItemKind,
        priority: AgendaPriority,
        reason: str,
        since: datetime,
        *,
        url: str | None = None,
        interview_id: uuid_mod.UUID | None = None,
    ) -> AgendaItem:
        assert app.id is not None  # callers skip unpersisted applications
        return AgendaItem(
            kind=kind,
            priority=priority,
            application_id=app.id,
            title=app.title,
            company=app.company,
            reason=reason,
            since=since,
            url=url,
            interview_id=interview_id,
        )
