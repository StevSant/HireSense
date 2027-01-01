import uuid
from datetime import datetime, timedelta, timezone

import pytest

from hiresense.submission.domain import (
    MALFORMED_AGENT_ACTION_REASON,
    SUBMIT_CLICKED_KEY,
    SUBMIT_INTENT_KEY,
    UNLABELLED_FIELDS_QUESTION_PREFIX,
    AnswerSource,
    AttemptAlreadyFinished,
    AttemptChangedWhileResuming,
    AttemptNotEscalated,
    AttemptNotFound,
    AttemptNotLeased,
    EscalateAction,
    FieldAnswer,
    FillFieldsAction,
    FormField,
    PageObservation,
    ResubmitConfirmationRequired,
    SubmissionEventKind,
    SubmissionService,
    SubmissionStatus,
    SubmitAction,
)


class _Repo:
    def __init__(self):
        self.rows = {}
        self.events = []
        self.created_today = 0

    def create(self, attempt):
        attempt = attempt.model_copy(
            update={"id": uuid.uuid4(), "created_at": datetime.now(timezone.utc)}
        )
        self.rows[attempt.id] = attempt
        self.created_today += 1
        return attempt

    def get(self, attempt_id):
        return self.rows.get(attempt_id)

    def update(self, attempt):
        self.rows[attempt.id] = attempt
        return attempt

    def update_if_status(self, attempt, *, allowed, expected_evidence=None, lease_token=None):
        current = self.rows.get(attempt.id)
        if current is None or current.status not in allowed:
            return None
        if expected_evidence is not None and current.evidence != expected_evidence:
            return None
        if lease_token is not None and current.lease_token != lease_token:
            return None
        self.rows[attempt.id] = attempt
        return attempt

    def mark_abandoned(self, attempt_id, *, now):
        current = self.rows.get(attempt_id)
        if current is None or current.status in SubmissionStatus.terminal():
            return None
        abandoned = current.model_copy(
            update={
                "status": SubmissionStatus.ABANDONED,
                "finished_at": now,
                "lease_expires_at": None,
                "lease_token": None,
            }
        )
        self.rows[attempt_id] = abandoned
        return abandoned

    def has_live_attempt(self, application_id):
        return any(
            a.application_id == application_id and a.status not in SubmissionStatus.terminal()
            for a in self.rows.values()
        )

    def count_created_since(self, since):
        return self.created_today

    def append_event(self, event):
        self.events.append(event)
        return event

    def next_seq(self, attempt_id):
        return len([e for e in self.events if e.attempt_id == attempt_id])

    def expire_leases(self, now, max_attempts):
        return 0

    def escalate_expired_submits(self, now, *, reason):
        return []

    def record_submit_intent(self, attempt_id, *, lease_token, now, lease_expires_at):
        attempt = self.rows.get(attempt_id)
        leased = (SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS)
        if attempt is None or attempt.status not in leased:
            return None
        if not lease_token or attempt.lease_token != lease_token:
            return None
        if attempt.lease_expires_at is None or attempt.lease_expires_at < now:
            return None
        stamped = attempt.model_copy(
            update={
                "evidence": {**attempt.evidence, "submit_intent_at": now.isoformat()},
                "lease_expires_at": lease_expires_at,
            }
        )
        self.rows[attempt_id] = stamped
        return stamped

    def renew_lease(self, attempt_id, *, lease_token, lease_expires_at):
        attempt = self.rows.get(attempt_id)
        leased = (SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS)
        if attempt is None or attempt.status not in leased:
            return None
        if not lease_token or attempt.lease_token != lease_token:
            return None
        renewed = attempt.model_copy(update={"lease_expires_at": lease_expires_at})
        self.rows[attempt_id] = renewed
        return renewed

    def lease(self, runner_id, capacity, lease_seconds, now):
        return []


class _Agent:
    def __init__(self, action=None):
        self.action = action

    async def next_action(self, *, observation, context):
        return self.action


class _Bank:
    def __init__(self, boom=False):
        self.remembered = []
        self.boom = boom

    async def remember(self, answers):
        if self.boom:
            raise RuntimeError("profile service down")
        self.remembered.extend(answers)


def _svc(repo=None, agent=None, bank=None, daily_cap=10, notifier=None):
    return SubmissionService(
        repo or _Repo(),
        agent or _Agent(),
        bank or _Bank(),
        daily_cap=daily_cap,
        lease_seconds=300,
        max_attempts=2,
        notifier=notifier,
    )


class _Notifier:
    def __init__(self, boom=False):
        self.sent = []
        self.boom = boom

    async def notify_submission_escalations(self, attempts):
        if self.boom:
            raise RuntimeError("smtp down")
        self.sent.append(list(attempts))
        return True


def _enqueue(svc, application_id=None):
    return svc.enqueue(
        application_id=application_id or uuid.uuid4(),
        job_id="j1",
        packet_id=uuid.uuid4(),
        channel="ats_form",
        target_url="https://x.test/apply",
    )


# The fencing token of the test runner's lease (#277).
_TOKEN = "lease-1"


def _claimed(svc):
    """An attempt a runner holds: observe refuses anything else (#275)."""
    attempt = _enqueue(svc)
    return svc._repo.update(
        attempt.model_copy(update={"status": SubmissionStatus.CLAIMED, "lease_token": _TOKEN})
    )


def test_daily_cap_blocks_further_enqueues():
    svc = _svc(daily_cap=1)
    assert _enqueue(svc) is not None
    assert _enqueue(svc) is None


def test_zero_daily_cap_disables_enqueue_entirely():
    assert _enqueue(_svc(daily_cap=0)) is None


def test_duplicate_live_attempt_is_refused():
    svc = _svc()
    app_id = uuid.uuid4()
    assert _enqueue(svc, app_id) is not None
    assert _enqueue(svc, app_id) is None


def test_terminal_attempt_does_not_block_a_new_one():
    repo = _Repo()
    svc = _svc(repo)
    app_id = uuid.uuid4()
    first = _enqueue(svc, app_id)
    repo.update(first.model_copy(update={"status": SubmissionStatus.FAILED}))
    assert _enqueue(svc, app_id) is not None


async def test_escalate_action_transitions_and_records_fields():
    repo = _Repo()
    svc = _svc(repo, agent=_Agent(EscalateAction(reason="no salary", fields=["#s"])))
    attempt = _claimed(svc)
    action = await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert isinstance(action, EscalateAction)
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.escalated_fields == ["#s"]
    assert stored.escalation_reason == "no salary"


async def test_observe_writes_an_audit_event():
    repo = _Repo()
    svc = _svc(repo, agent=_Agent(SubmitAction(selector="#go", dry_run=True)))
    attempt = _claimed(svc)
    await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert len(repo.events) == 1
    assert repo.events[0].payload["dry_run"] is True


async def test_pii_values_are_hashed_on_the_audit_tape():
    repo = _Repo()
    fills = [
        FieldAnswer(
            selector="#e",
            canonical_key="email",
            value="me@example.com",
            confidence=1.0,
            source=AnswerSource.DETERMINISTIC_MAP,
        ),
        FieldAnswer(
            selector="#w",
            canonical_key=None,
            value="I want this job because it is interesting.",
            confidence=0.9,
            source=AnswerSource.LLM,
        ),
    ]
    svc = _svc(repo, agent=_Agent(FillFieldsAction(fills=fills)))
    attempt = _claimed(svc)
    await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)

    recorded = repo.events[0].payload["fills"]
    assert recorded[0]["value"].startswith("sha256:")
    assert "me@example.com" not in recorded[0]["value"]
    # Free-text answers are kept verbatim: they went out under the user's name.
    assert recorded[1]["value"] == "I want this job because it is interesting."
    assert recorded[1]["generated"] is True


async def test_observe_on_a_missing_attempt_raises():
    with pytest.raises(ValueError):
        await _svc().observe(uuid.uuid4(), observation=None, context=None, lease_token=_TOKEN)


async def test_resume_writes_answers_to_the_bank_and_requeues():
    repo, bank = _Repo(), _Bank()
    svc = _svc(repo, bank=bank)
    attempt = _enqueue(svc)
    repo.update(
        attempt.model_copy(
            update={
                "status": SubmissionStatus.ESCALATED,
                "escalated_fields": ["#s"],
                "escalation_reason": "Desired salary",
            }
        )
    )
    resumed = await svc.resume(attempt.id, {"Desired salary": "70000 EUR"})
    assert resumed.status is SubmissionStatus.QUEUED
    assert resumed.escalated_fields == []
    assert resumed.escalation_reason is None
    assert bank.remembered == [("Desired salary", "70000 EUR")]


async def test_resume_still_requeues_when_the_write_back_fails():
    repo = _Repo()
    svc = _svc(repo, bank=_Bank(boom=True))
    attempt = _enqueue(svc)
    repo.update(attempt.model_copy(update={"status": SubmissionStatus.ESCALATED}))
    resumed = await svc.resume(attempt.id, {"Q": "A"})
    assert resumed.status is SubmissionStatus.QUEUED


async def test_resume_ignores_blank_answers():
    repo, bank = _Repo(), _Bank()
    svc = _svc(repo, bank=bank)
    attempt = _enqueue(svc)
    repo.update(attempt.model_copy(update={"status": SubmissionStatus.ESCALATED}))
    await svc.resume(attempt.id, {"Q": "   "})
    assert bank.remembered == []


def test_abandon_is_terminal():
    svc = _svc()
    attempt = _enqueue(svc)
    abandoned = svc.abandon(attempt.id)
    assert abandoned.status is SubmissionStatus.ABANDONED
    assert abandoned.finished_at is not None


def test_complete_records_evidence():
    svc = _svc()
    attempt = _claimed(svc)
    done = svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.SUBMITTED,
        evidence={"final_url": "https://x.test/thanks"},
    )
    assert done.status is SubmissionStatus.SUBMITTED
    assert done.evidence["final_url"] == "https://x.test/thanks"


def test_runner_escalation_reaches_the_review_queue_and_the_audit_tape():
    """The runner escalates on its own when a selector fails its target check.
    That reason must surface like a server-side escalation, not as a bare row."""
    repo = _Repo()
    svc = _svc(repo=repo)
    attempt = _claimed(svc)
    done = svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={"reason": "Selector '#go' resolves to 0 elements", "fields": ["#go"]},
    )
    assert done.status is SubmissionStatus.ESCALATED
    assert done.escalation_reason == "Selector '#go' resolves to 0 elements"
    # A selector is not a question: it stays on the tape, not in the review queue.
    assert done.escalated_fields == []
    assert repo.events[-1].payload["reason"] == done.escalation_reason
    assert repo.events[-1].payload["fields"] == ["#go"]


def test_runner_escalation_without_a_reason_still_explains_itself():
    svc = _svc()
    attempt = _claimed(svc)
    done = svc.complete(
        attempt.id, lease_token=_TOKEN, status=SubmissionStatus.ESCALATED, evidence={"fields": "x"}
    )
    assert done.escalation_reason
    assert done.escalated_fields == []


async def test_resume_after_a_runner_escalation_does_not_teach_the_answer_bank():
    """A reply to a runner escalation is not an answer to a screening question."""
    repo, bank = _Repo(), _Bank()
    svc = _svc(repo, bank=bank)
    attempt = _claimed(svc)
    svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={"reason": "Selector mismatch", "fields": ["button:nth-of-type(1)"]},
    )
    resumed = await svc.resume(attempt.id, {"button:nth-of-type(1)": "yes"})
    assert resumed.status is SubmissionStatus.QUEUED
    assert bank.remembered == []
    # The marker does not outlive the escalation it describes.
    assert "escalated_by" not in resumed.evidence


def _escalate_after_submit(svc, attempt):
    return svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={
            "reason": "Submit was clicked but the form did not leave the page",
            "fields": ["#go"],
            "submit_clicked": True,
            "dry_run": False,
        },
    )


async def test_resume_after_a_live_submit_click_is_refused_without_confirmation():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _claimed(svc)
    _escalate_after_submit(svc, attempt)
    with pytest.raises(ResubmitConfirmationRequired):
        await svc.resume(attempt.id, {})
    # Refused means untouched: still escalated, not back in the queue.
    assert repo.get(attempt.id).status is SubmissionStatus.ESCALATED


async def test_resume_after_a_live_submit_click_requeues_when_confirmed():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _claimed(svc)
    _escalate_after_submit(svc, attempt)
    resumed = await svc.resume(attempt.id, {}, confirm_resubmit=True)
    assert resumed.status is SubmissionStatus.QUEUED
    # The flag is cleared so a later, pre-submit escalation is not blocked by it.
    assert "submit_clicked" not in resumed.evidence
    assert resumed.evidence["reason"].startswith("Submit was clicked")


async def test_resume_of_a_pre_submit_runner_escalation_needs_no_confirmation():
    svc = _svc()
    attempt = _claimed(svc)
    svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={"reason": "Selector '#go' resolves to 0 elements", "fields": ["#go"]},
    )
    resumed = await svc.resume(attempt.id, {})
    assert resumed.status is SubmissionStatus.QUEUED


def _leased(repo, svc):
    attempt = _enqueue(svc)
    return repo.update(
        attempt.model_copy(
            update={
                "status": SubmissionStatus.IN_PROGRESS,
                "lease_expires_at": datetime.now(timezone.utc) + timedelta(seconds=60),
                "lease_token": _TOKEN,
            }
        )
    )


def test_submit_intent_stamps_the_checkpoint_and_records_it_on_the_tape():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    stamped = svc.record_submit_intent(attempt.id, selector="#go", lease_token=_TOKEN)
    assert stamped.evidence[SUBMIT_INTENT_KEY]
    assert repo.events[-1].kind is SubmissionEventKind.SUBMIT
    assert repo.events[-1].payload == {
        "checkpoint": SUBMIT_INTENT_KEY,
        "selector": "#go",
        "dry_run": False,
    }


def test_submit_intent_is_refused_without_a_live_lease():
    repo = _Repo()
    svc = _svc(repo)
    queued = _enqueue(svc)
    with pytest.raises(AttemptNotLeased):
        svc.record_submit_intent(queued.id, selector="#go", lease_token=_TOKEN)
    assert SUBMIT_INTENT_KEY not in repo.get(queued.id).evidence
    assert repo.events == []


def test_submit_intent_on_a_missing_attempt_raises_not_found():
    with pytest.raises(ValueError):
        _svc().record_submit_intent(uuid.uuid4(), selector="#go", lease_token=_TOKEN)


async def test_escalation_after_the_checkpoint_keeps_the_resubmit_guard():
    """Whatever the runner reports, short of "submitted", once the checkpoint is
    set the resume guard must still see that a live click was attempted."""
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    svc.record_submit_intent(attempt.id, selector="#go", lease_token=_TOKEN)
    done = svc.complete(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={"reason": "no evidence keys"},
    )
    assert done.evidence[SUBMIT_CLICKED_KEY] is True
    assert done.evidence[SUBMIT_INTENT_KEY]
    with pytest.raises(ResubmitConfirmationRequired):
        await svc.resume(attempt.id, {})
    resumed = await svc.resume(attempt.id, {}, confirm_resubmit=True)
    # A confirmed re-submit starts clean: no stale checkpoint.
    assert SUBMIT_INTENT_KEY not in resumed.evidence
    assert SUBMIT_CLICKED_KEY not in resumed.evidence


def test_successful_submit_after_the_checkpoint_is_not_flagged():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    svc.record_submit_intent(attempt.id, selector="#go", lease_token=_TOKEN)
    done = svc.complete(
        attempt.id, lease_token=_TOKEN, status=SubmissionStatus.SUBMITTED, evidence={}
    )
    assert SUBMIT_CLICKED_KEY not in done.evidence
    assert done.evidence[SUBMIT_INTENT_KEY]


# --- #270: escalation hygiene ----------------------------------------------


async def test_runner_escalation_notifies_like_a_server_escalation():
    notifier = _Notifier()
    svc = _svc(notifier=notifier)
    attempt = _claimed(svc)
    done = await svc.report_outcome(
        attempt.id,
        lease_token=_TOKEN,
        status=SubmissionStatus.ESCALATED,
        evidence={"reason": "Selector '#go' resolves to 0 elements", "fields": ["#go"]},
    )
    assert done.status is SubmissionStatus.ESCALATED
    assert [[a.id for a in batch] for batch in notifier.sent] == [[attempt.id]]
    assert notifier.sent[0][0].escalation_reason == "Selector '#go' resolves to 0 elements"


async def test_runner_success_does_not_notify():
    notifier = _Notifier()
    svc = _svc(notifier=notifier)
    attempt = _claimed(svc)
    await svc.report_outcome(
        attempt.id, lease_token=_TOKEN, status=SubmissionStatus.SUBMITTED, evidence={}
    )
    assert notifier.sent == []


async def test_a_failed_notification_does_not_fail_the_runner_report():
    svc = _svc(notifier=_Notifier(boom=True))
    attempt = _claimed(svc)
    done = await svc.report_outcome(
        attempt.id, lease_token=_TOKEN, status=SubmissionStatus.ESCALATED, evidence={}
    )
    assert done.status is SubmissionStatus.ESCALATED


def _observation(*fields):
    return PageObservation(
        url="https://x.test/apply",
        fields=[FormField(selector=s, label=label, field_type="text") for s, label in fields],
    )


async def test_server_escalation_lists_questions_not_selectors():
    """#270: escalated_fields feed the answer bank, so they must be questions."""
    repo = _Repo()
    agent = _Agent(
        EscalateAction(
            reason="Needs a human answer",
            fields=["#salary", "div:nth-of-type(2) > input:nth-of-type(1)", "#dup", "Visa?"],
        )
    )
    svc = _svc(repo, agent=agent)
    attempt = _claimed(svc)
    observation = _observation(
        ("#salary", "  Desired   salary "),
        ("div:nth-of-type(2) > input:nth-of-type(1)", ""),
        ("#dup", "Desired salary"),
    )
    await svc.observe(attempt.id, observation=observation, context=None, lease_token=_TOKEN)

    stored = repo.get(attempt.id)
    # Labelled selectors become their label (deduplicated); the unlabelled one
    # has no question to answer and is dropped; a plain question is kept.
    assert stored.escalated_fields == ["Desired salary", "Visa?"]
    # The audit tape still records exactly what the agent named.
    assert repo.events[-1].payload["fields"] == [
        "#salary",
        "div:nth-of-type(2) > input:nth-of-type(1)",
        "#dup",
        "Visa?",
    ]


async def test_resume_of_a_server_escalation_teaches_the_bank_the_question():
    repo, bank = _Repo(), _Bank()
    agent = _Agent(EscalateAction(reason="Needs a human answer", fields=["#salary"]))
    svc = _svc(repo, agent=agent, bank=bank)
    attempt = _claimed(svc)
    await svc.observe(
        attempt.id,
        observation=_observation(("#salary", "Desired salary")),
        context=None,
        lease_token=_TOKEN,
    )
    [question] = repo.get(attempt.id).escalated_fields
    await svc.resume(attempt.id, {question: "70000 EUR"})
    assert bank.remembered == [("Desired salary", "70000 EUR")]


# --- #275: resume and heartbeat status guards -------------------------------


@pytest.mark.parametrize(
    "status",
    [
        SubmissionStatus.QUEUED,
        SubmissionStatus.CLAIMED,
        SubmissionStatus.IN_PROGRESS,
        SubmissionStatus.SUBMITTED,
        SubmissionStatus.ABANDONED,
    ],
)
async def test_resume_is_refused_unless_the_attempt_is_escalated(status):
    repo, bank = _Repo(), _Bank()
    svc = _svc(repo, bank=bank)
    attempt = repo.update(_enqueue(svc).model_copy(update={"status": status}))
    with pytest.raises(AttemptNotEscalated):
        await svc.resume(attempt.id, {"Q": "A"}, confirm_resubmit=True)
    # Refused means untouched, and nothing is taught to the answer bank.
    assert repo.get(attempt.id) == attempt
    assert bank.remembered == []


async def test_resume_of_an_in_progress_attempt_keeps_its_checkpoint():
    """The #275 hole: an in-progress attempt with a submit checkpoint (its runner
    may be about to click) must not be re-queued, even with confirmation."""
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    svc.record_submit_intent(attempt.id, selector="#go", lease_token=_TOKEN)
    with pytest.raises(AttemptNotEscalated):
        await svc.resume(attempt.id, {}, confirm_resubmit=True)
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.IN_PROGRESS
    assert stored.evidence[SUBMIT_INTENT_KEY]


async def test_resume_with_only_the_submit_checkpoint_needs_confirmation():
    """`submit_intent_at` alone (no `submit_clicked`) still means the click may
    have happened, so the resubmit guard applies."""
    repo = _Repo()
    svc = _svc(repo)
    attempt = _enqueue(svc)
    repo.update(
        attempt.model_copy(
            update={
                "status": SubmissionStatus.ESCALATED,
                "evidence": {SUBMIT_INTENT_KEY: "2026-11-30T10:00:00+00:00"},
            }
        )
    )
    with pytest.raises(ResubmitConfirmationRequired):
        await svc.resume(attempt.id, {})
    assert repo.get(attempt.id).status is SubmissionStatus.ESCALATED
    resumed = await svc.resume(attempt.id, {}, confirm_resubmit=True)
    assert resumed.status is SubmissionStatus.QUEUED
    assert SUBMIT_INTENT_KEY not in resumed.evidence


def test_heartbeat_extends_a_held_lease():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    beat = svc.heartbeat(attempt.id, lease_token=_TOKEN)
    assert beat.lease_expires_at > attempt.lease_expires_at
    assert beat.status is SubmissionStatus.IN_PROGRESS


@pytest.mark.parametrize(
    "status",
    [SubmissionStatus.QUEUED, SubmissionStatus.ESCALATED, SubmissionStatus.ABANDONED],
)
def test_heartbeat_on_an_attempt_no_runner_holds_changes_nothing(status):
    repo = _Repo()
    svc = _svc(repo)
    attempt = repo.update(_leased(repo, svc).model_copy(update={"status": status}))
    with pytest.raises(AttemptNotLeased):
        svc.heartbeat(attempt.id, lease_token=_TOKEN)
    assert repo.get(attempt.id) == attempt


def test_heartbeat_on_a_missing_attempt_returns_none():
    assert _svc().heartbeat(uuid.uuid4(), lease_token=_TOKEN) is None


# --- #275: escalations whose every field is unlabelled -----------------------


async def test_all_unlabelled_fields_keep_a_placeholder_question_quoting_the_reason():
    repo = _Repo()
    agent = _Agent(
        EscalateAction(
            reason="Two  required\nfields cannot be grounded",
            fields=["div > input:nth-of-type(1)", "div > input:nth-of-type(2)"],
        )
    )
    svc = _svc(repo, agent=agent)
    attempt = _claimed(svc)
    observation = _observation(
        ("div > input:nth-of-type(1)", ""), ("div > input:nth-of-type(2)", "   ")
    )
    await svc.observe(attempt.id, observation=observation, context=None, lease_token=_TOKEN)

    [question] = repo.get(attempt.id).escalated_fields
    assert question.startswith(UNLABELLED_FIELDS_QUESTION_PREFIX)
    assert '"Two required fields cannot be grounded"' in question
    # Never a selector: that is what #270 keeps out of the review queue.
    assert "nth-of-type" not in question


async def test_an_escalation_naming_no_fields_gets_no_placeholder():
    """A field-less escalation (a captcha, say) asks no question; the placeholder
    is only for fields that existed but could not be labelled."""
    repo = _Repo()
    svc = _svc(repo, agent=_Agent(EscalateAction(reason="captcha", fields=[])))
    attempt = _claimed(svc)
    await svc.observe(attempt.id, observation=_observation(), context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).escalated_fields == []


async def test_a_labelled_field_leaves_no_placeholder():
    repo = _Repo()
    agent = _Agent(EscalateAction(reason="x", fields=["#salary", "div > input"]))
    svc = _svc(repo, agent=agent)
    attempt = _claimed(svc)
    observation = _observation(("#salary", "Desired salary"), ("div > input", ""))
    await svc.observe(attempt.id, observation=observation, context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).escalated_fields == ["Desired salary"]


async def test_the_placeholder_answer_never_reaches_the_answer_bank():
    repo, bank = _Repo(), _Bank()
    agent = _Agent(EscalateAction(reason="Unlabelled", fields=["#a", "#b"]))
    svc = _svc(repo, agent=agent, bank=bank)
    attempt = _claimed(svc)
    observation = _observation(("#a", ""), ("#b", ""), ("#c", "Start date"))
    await svc.observe(attempt.id, observation=observation, context=None, lease_token=_TOKEN)
    [placeholder] = repo.get(attempt.id).escalated_fields

    resumed = await svc.resume(
        attempt.id, {placeholder: "They are optional, skip them", "Start date": "March"}
    )
    assert resumed.status is SubmissionStatus.QUEUED
    # Real questions are still taught; the placeholder is not a question.
    assert bank.remembered == [("Start date", "March")]


# --- #275 follow-up: observe only for an attempt a runner holds ---------------


@pytest.mark.parametrize(
    "status",
    [SubmissionStatus.QUEUED, SubmissionStatus.ESCALATED, SubmissionStatus.ABANDONED],
)
async def test_observe_is_refused_unless_a_runner_holds_the_attempt(status):
    repo, notifier = _Repo(), _Notifier()
    agent = _Agent(EscalateAction(reason="x", fields=["#s"]))
    svc = _svc(repo, agent=agent, notifier=notifier)
    attempt = repo.update(_enqueue(svc).model_copy(update={"status": status}))
    with pytest.raises(AttemptNotLeased):
        await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    # Nothing changed: no status flip, no tape entry, no email.
    assert repo.get(attempt.id) == attempt
    assert repo.events == []
    assert notifier.sent == []


class _AbandoningAgent:
    """Simulates a human abandoning the attempt while the LLM is thinking."""

    def __init__(self, svc, action):
        self.svc = svc
        self.action = action
        self.attempt_id = None

    async def next_action(self, *, observation, context):
        self.svc.abandon(self.attempt_id)
        return self.action


async def test_an_escalation_does_not_overwrite_an_abandon_made_during_the_llm_call():
    repo, notifier = _Repo(), _Notifier()
    svc = _svc(repo, notifier=notifier)
    agent = _AbandoningAgent(svc, EscalateAction(reason="x", fields=["#s"]))
    svc._agent = agent
    attempt = _claimed(svc)
    agent.attempt_id = attempt.id
    with pytest.raises(AttemptNotLeased):
        await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).status is SubmissionStatus.ABANDONED
    assert notifier.sent == []


async def test_a_non_escalate_action_is_withheld_once_the_attempt_is_abandoned():
    repo = _Repo()
    svc = _svc(repo)
    agent = _AbandoningAgent(svc, SubmitAction(selector="#go", dry_run=False))
    svc._agent = agent
    attempt = _claimed(svc)
    agent.attempt_id = attempt.id
    with pytest.raises(AttemptNotLeased):
        await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).status is SubmissionStatus.ABANDONED
    # The tape still says what the agent decided.
    assert repo.events[-1].kind is SubmissionEventKind.SUBMIT


async def test_observe_moves_a_claimed_attempt_to_in_progress():
    repo = _Repo()
    svc = _svc(repo, agent=_Agent(SubmitAction(selector="#go", dry_run=True)))
    attempt = _claimed(svc)
    await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).status is SubmissionStatus.IN_PROGRESS


# --- #275 follow-up: resume is one atomic read-check-write -------------------


class _RacingRepo(_Repo):
    """Lets a test change the row between resume's read and its write."""

    def __init__(self):
        super().__init__()
        self.before_write = None

    def update_if_status(self, attempt, *, allowed, expected_evidence=None):
        if self.before_write is not None:
            hook, self.before_write = self.before_write, None
            hook()
        return super().update_if_status(
            attempt, allowed=allowed, expected_evidence=expected_evidence
        )


def _escalated(repo, svc, evidence=None):
    attempt = _enqueue(svc)
    return repo.update(
        attempt.model_copy(
            update={"status": SubmissionStatus.ESCALATED, "evidence": evidence or {}}
        )
    )


async def test_resume_does_not_requeue_an_attempt_abandoned_mid_resume():
    repo = _RacingRepo()
    svc = _svc(repo)
    attempt = _escalated(repo, svc)
    repo.before_write = lambda: svc.abandon(attempt.id)
    with pytest.raises(AttemptNotEscalated):
        await svc.resume(attempt.id, {})
    assert repo.get(attempt.id).status is SubmissionStatus.ABANDONED


async def test_resume_refuses_when_the_click_marker_lands_mid_resume_even_if_confirmed():
    """The human confirmed a re-run of a pre-click escalation; if a late runner
    report now says submit was clicked, that confirmation did not cover it."""
    repo = _RacingRepo()
    svc = _svc(repo)
    attempt = _escalated(repo, svc)

    def late_click():
        stored = repo.get(attempt.id)
        repo.update(stored.model_copy(update={"evidence": {SUBMIT_CLICKED_KEY: True}}))

    repo.before_write = late_click
    with pytest.raises(ResubmitConfirmationRequired):
        await svc.resume(attempt.id, {}, confirm_resubmit=True)
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.evidence[SUBMIT_CLICKED_KEY] is True


async def test_resume_retries_once_when_harmless_evidence_changed_mid_resume():
    repo = _RacingRepo()
    svc = _svc(repo)
    attempt = _escalated(repo, svc, evidence={"reason": "old"})

    def note():
        stored = repo.get(attempt.id)
        repo.update(stored.model_copy(update={"evidence": {"reason": "new"}}))

    repo.before_write = note
    resumed = await svc.resume(attempt.id, {})
    assert resumed.status is SubmissionStatus.QUEUED
    assert resumed.evidence == {"reason": "new"}


# --- #277: every runner call is fenced by the lease token ---------------------


@pytest.mark.parametrize("token", ["someone-elses-lease", None, ""])
async def test_runner_calls_under_another_lease_are_refused_and_change_nothing(token):
    repo, notifier = _Repo(), _Notifier()
    agent = _Agent(EscalateAction(reason="x", fields=[]))
    svc = _svc(repo, agent=agent, notifier=notifier)
    attempt = _leased(repo, svc)

    with pytest.raises(AttemptNotLeased):
        svc.heartbeat(attempt.id, lease_token=token)
    with pytest.raises(AttemptNotLeased):
        svc.record_submit_intent(attempt.id, selector="#go", lease_token=token)
    with pytest.raises(AttemptNotLeased):
        await svc.observe(attempt.id, observation=None, context=None, lease_token=token)
    with pytest.raises(AttemptNotLeased):
        await svc.report_outcome(
            attempt.id, status=SubmissionStatus.SUBMITTED, evidence={}, lease_token=token
        )

    assert repo.get(attempt.id) == attempt
    assert repo.events == []
    assert notifier.sent == []


def test_a_stale_runner_escalation_is_not_put_on_the_tape():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    with pytest.raises(AttemptNotLeased):
        svc.complete(
            attempt.id,
            status=SubmissionStatus.ESCALATED,
            evidence={"reason": "mismatch"},
            lease_token="stale",
        )
    assert repo.events == []


def test_a_completed_attempt_drops_its_lease_token():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    done = svc.complete(attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN)
    assert done.lease_token is None
    # The finished runner cannot report again.
    with pytest.raises(AttemptNotLeased):
        svc.complete(attempt.id, status=SubmissionStatus.FAILED, lease_token=_TOKEN)


async def test_an_observe_escalation_ends_the_lease():
    repo = _Repo()
    svc = _svc(repo, agent=_Agent(EscalateAction(reason="captcha", fields=[])))
    attempt = _claimed(svc)
    await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert repo.get(attempt.id).lease_token is None


async def test_resume_clears_the_lease_token():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _escalated(repo, svc)
    repo.update(repo.get(attempt.id).model_copy(update={"lease_token": "old"}))
    resumed = await svc.resume(attempt.id, {})
    assert resumed.lease_token is None


# --- #277: a malformed agent action escalates, it is not a "not found" --------


class _BrokenAgent:
    async def next_action(self, *, observation, context):
        SubmitAction.model_validate({"selector": None})  # raises ValidationError


async def test_a_malformed_agent_action_escalates_with_a_reason():
    repo, notifier = _Repo(), _Notifier()
    svc = _svc(repo, agent=_BrokenAgent(), notifier=notifier)
    attempt = _claimed(svc)
    action = await svc.observe(attempt.id, observation=None, context=None, lease_token=_TOKEN)
    assert isinstance(action, EscalateAction)
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.escalation_reason == MALFORMED_AGENT_ACTION_REASON
    assert stored.escalated_fields == []
    assert repo.events[-1].kind is SubmissionEventKind.ESCALATE
    assert [[a.id for a in batch] for batch in notifier.sent] == [[attempt.id]]


async def test_a_missing_attempt_raises_attempt_not_found():
    with pytest.raises(AttemptNotFound):
        await _svc().observe(uuid.uuid4(), observation=None, context=None, lease_token=_TOKEN)


# --- #277: a resume that keeps losing the race says so ----------------------


async def test_resume_that_keeps_racing_a_change_asks_to_refresh_and_retry():
    """Still escalated, but rewritten before each compare-and-set: not
    AttemptNotEscalated (it is), but a distinct "changed, retry" refusal."""
    repo = _RacingRepo()
    svc = _svc(repo)
    attempt = _escalated(repo, svc, evidence={"reason": "v0"})
    versions = iter(range(1, 10))

    def bump():
        stored = repo.get(attempt.id)
        repo.update(stored.model_copy(update={"evidence": {"reason": f"v{next(versions)}"}}))
        repo.before_write = bump

    repo.before_write = bump
    with pytest.raises(AttemptChangedWhileResuming) as refused:
        await svc.resume(attempt.id, {})
    assert "Refresh the review queue and try again" in str(refused.value)
    assert repo.get(attempt.id).status is SubmissionStatus.ESCALATED


# --- #277: complete and abandon cannot overwrite each other -------------------


def test_a_runner_report_after_an_abandon_is_dropped():
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    svc.abandon(attempt.id)
    with pytest.raises(AttemptNotLeased):
        svc.complete(attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN)
    assert repo.get(attempt.id).status is SubmissionStatus.ABANDONED


@pytest.mark.parametrize(
    "status",
    [SubmissionStatus.SUBMITTED, SubmissionStatus.FAILED, SubmissionStatus.ABANDONED],
)
def test_abandon_is_refused_once_the_attempt_finished(status):
    repo = _Repo()
    svc = _svc(repo)
    attempt = repo.update(_enqueue(svc).model_copy(update={"status": status}))
    with pytest.raises(AttemptAlreadyFinished):
        svc.abandon(attempt.id)
    assert repo.get(attempt.id) == attempt


def test_abandon_keeps_evidence_written_after_it_was_read():
    """Only status, finish time and lease are written: a checkpoint the runner
    stamped a moment earlier survives."""
    repo = _Repo()
    svc = _svc(repo)
    attempt = _leased(repo, svc)
    svc.record_submit_intent(attempt.id, selector="#go", lease_token=_TOKEN)
    abandoned = svc.abandon(attempt.id)
    assert abandoned.status is SubmissionStatus.ABANDONED
    assert abandoned.evidence[SUBMIT_INTENT_KEY]
    assert abandoned.lease_token is None
    # The runner is fenced out.
    with pytest.raises(AttemptNotLeased):
        svc.heartbeat(attempt.id, lease_token=_TOKEN)


def test_abandon_of_a_missing_attempt_raises_not_found():
    with pytest.raises(AttemptNotFound):
        _svc().abandon(uuid.uuid4())


async def test_an_escalation_keeps_drafts_and_options_until_it_is_resumed():
    repo = _Repo()
    action = EscalateAction(reason="unsure", fields=["#why", "#visa"], drafts={"#why": "Draft."})
    svc = _svc(repo, _Agent(action))
    attempt = _claimed(svc)
    observation = PageObservation(
        url="https://x.test",
        title="",
        fields=[
            FormField(selector="#why", label="Why  us?", field_type="textarea"),
            FormField(selector="#visa", label="Visa?", field_type="select", options=["Yes", "No"]),
        ],
    )
    await svc.observe(attempt.id, observation, None, lease_token=_TOKEN)

    stored = repo.get(attempt.id)
    assert stored.escalated_fields == ["Why us?", "Visa?"]
    assert stored.evidence == {"drafts": {"Why us?": "Draft."}, "options": {"Visa?": ["Yes", "No"]}}

    resumed = await svc.resume(attempt.id, {"Why us?": "Mine.", "Visa?": "No"})
    assert resumed.evidence == {}
