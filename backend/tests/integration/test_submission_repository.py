import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.shared.infrastructure import registry  # noqa: F401  (populates metadata)
from hiresense.shared.infrastructure.database import Base
from hiresense.submission.domain import (
    MECHANICAL_EVENT_KINDS,
    SUBMIT_CLICKED_KEY,
    SUBMIT_INTENT_KEY,
    SubmissionAttempt,
    SubmissionEvent,
    SubmissionEventKind,
    SubmissionStatus,
)
from hiresense.submission.infrastructure import SubmissionRepositoryImpl


@pytest.fixture()
def repo():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return SubmissionRepositoryImpl(session_factory=sessionmaker(bind=engine))


def _attempt(**kw):
    base = dict(
        application_id=uuid.uuid4(),
        job_id="j1",
        channel="ats_form",
        target_url="https://x.test/apply",
    )
    base.update(kw)
    return SubmissionAttempt(**base)


def test_lease_claims_each_attempt_at_most_once(repo):
    repo.create(_attempt())
    repo.create(_attempt())
    now = datetime.now(timezone.utc)
    first = repo.lease("runner-a", capacity=1, lease_seconds=300, now=now)
    second = repo.lease("runner-b", capacity=5, lease_seconds=300, now=now)
    assert len(first) == 1
    assert len(second) == 1
    assert first[0].id != second[0].id
    assert first[0].status is SubmissionStatus.CLAIMED
    assert first[0].runner_id == "runner-a"
    assert repo.lease("runner-c", capacity=5, lease_seconds=300, now=now) == []


def test_lease_with_no_capacity_claims_nothing(repo):
    repo.create(_attempt())
    assert repo.lease("r", capacity=0, lease_seconds=300, now=datetime.now(timezone.utc)) == []


def test_expired_lease_requeues_until_max_attempts(repo):
    created = repo.create(_attempt())
    now = datetime.now(timezone.utc)
    repo.lease("runner-a", capacity=1, lease_seconds=60, now=now)
    later = now + timedelta(seconds=120)

    assert repo.expire_leases(later, max_attempts=2) == 1
    requeued = repo.get(created.id)
    assert requeued.status is SubmissionStatus.QUEUED
    assert requeued.attempt_no == 2

    repo.lease("runner-a", capacity=1, lease_seconds=60, now=later)
    assert repo.expire_leases(later + timedelta(seconds=120), max_attempts=2) == 1
    exhausted = repo.get(created.id)
    assert exhausted.status is SubmissionStatus.FAILED
    assert exhausted.finished_at is not None


def test_live_lease_is_not_expired(repo):
    repo.create(_attempt())
    now = datetime.now(timezone.utc)
    repo.lease("runner-a", capacity=1, lease_seconds=300, now=now)
    assert repo.expire_leases(now + timedelta(seconds=10), max_attempts=2) == 0


def test_has_live_attempt_ignores_terminal_rows(repo):
    app_id = uuid.uuid4()
    created = repo.create(_attempt(application_id=app_id))
    assert repo.has_live_attempt(app_id) is True
    repo.update(created.model_copy(update={"status": SubmissionStatus.SUBMITTED}))
    assert repo.has_live_attempt(app_id) is False


def test_count_created_since_windows_correctly(repo):
    repo.create(_attempt())
    now = datetime.now(timezone.utc)
    assert repo.count_created_since(now - timedelta(hours=1)) == 1
    assert repo.count_created_since(now + timedelta(hours=1)) == 0


def test_list_filters_by_status(repo):
    escalated = repo.create(_attempt())
    repo.create(_attempt())
    repo.update(escalated.model_copy(update={"status": SubmissionStatus.ESCALATED}))
    rows = repo.list(status=SubmissionStatus.ESCALATED, limit=10)
    assert [r.id for r in rows] == [escalated.id]


def test_events_are_ordered_by_seq(repo):
    created = repo.create(_attempt())
    for seq, kind in enumerate([SubmissionEventKind.NAVIGATE, SubmissionEventKind.FILL]):
        repo.append_event(
            SubmissionEvent(attempt_id=created.id, seq=seq, kind=kind, payload={"i": seq})
        )
    assert [e.seq for e in repo.events(created.id)] == [0, 1]


def test_next_seq_starts_at_zero_and_increments(repo):
    created = repo.create(_attempt())
    assert repo.next_seq(created.id) == 0
    repo.append_event(
        SubmissionEvent(attempt_id=created.id, seq=0, kind=SubmissionEventKind.NAVIGATE)
    )
    assert repo.next_seq(created.id) == 1


def _tape_with_every_kind(repo):
    created = repo.create(_attempt())
    for seq, kind in enumerate(SubmissionEventKind):
        repo.append_event(SubmissionEvent(attempt_id=created.id, seq=seq, kind=kind))
    return created


def test_prune_drops_only_old_mechanical_events(repo):
    created = _tape_with_every_kind(repo)
    # A cutoff in the future makes every row "older than" it.
    cutoff = datetime.now(timezone.utc) + timedelta(days=1)

    pruned = repo.prune_events_older_than(cutoff, MECHANICAL_EVENT_KINDS)

    assert pruned == len(MECHANICAL_EVENT_KINDS)
    survivors = {e.kind for e in repo.events(created.id)}
    assert survivors == set(SubmissionEventKind) - MECHANICAL_EVENT_KINDS
    for kept in (
        SubmissionEventKind.FILL,
        SubmissionEventKind.LLM_DECISION,
        SubmissionEventKind.ESCALATE,
        SubmissionEventKind.SUBMIT,
    ):
        assert kept in survivors


def test_prune_keeps_recent_mechanical_events(repo):
    created = _tape_with_every_kind(repo)
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)

    assert repo.prune_events_older_than(cutoff, MECHANICAL_EVENT_KINDS) == 0
    assert len(repo.events(created.id)) == len(SubmissionEventKind)


def test_prune_with_no_kinds_deletes_nothing(repo):
    created = _tape_with_every_kind(repo)
    cutoff = datetime.now(timezone.utc) + timedelta(days=1)

    assert repo.prune_events_older_than(cutoff, frozenset()) == 0
    assert len(repo.events(created.id)) == len(SubmissionEventKind)


def test_escalation_fields_round_trip(repo):
    created = repo.create(_attempt())
    updated = repo.update(
        created.model_copy(
            update={
                "status": SubmissionStatus.ESCALATED,
                "escalated_fields": ["#salary", "#start"],
                "escalation_reason": "Needs a human answer",
            }
        )
    )
    assert updated.escalated_fields == ["#salary", "#start"]
    assert repo.get(created.id).escalation_reason == "Needs a human answer"


def _leased_with_checkpoint(repo, now):
    created = repo.create(_attempt())
    [leased] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=now)
    stamped = repo.record_submit_intent(
        created.id,
        lease_token=leased.lease_token,
        now=now,
        lease_expires_at=now + timedelta(seconds=60),
    )
    assert stamped is not None
    return created


def test_submit_intent_is_stamped_only_under_a_live_lease(repo):
    now = datetime.now(timezone.utc)
    queued = repo.create(_attempt())
    # Not leased: refused.
    assert (
        repo.record_submit_intent(queued.id, lease_token="t", now=now, lease_expires_at=now) is None
    )
    [leased] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=now)
    token = leased.lease_token
    # Lease already expired: refused, so the checkpoint cannot race a sweep.
    late = now + timedelta(seconds=120)
    assert (
        repo.record_submit_intent(queued.id, lease_token=token, now=late, lease_expires_at=late)
        is None
    )
    # Someone else's lease, or no lease token at all: refused (#277).
    for wrong in ("not-the-token", None, ""):
        assert (
            repo.record_submit_intent(
                queued.id, lease_token=wrong, now=now, lease_expires_at=now + timedelta(seconds=300)
            )
            is None
        )
    assert SUBMIT_INTENT_KEY not in repo.get(queued.id).evidence

    stamped = repo.record_submit_intent(
        queued.id, lease_token=token, now=now, lease_expires_at=now + timedelta(seconds=300)
    )
    assert stamped is not None
    assert stamped.evidence[SUBMIT_INTENT_KEY] == now.isoformat()


def test_expired_checkpointed_lease_is_escalated_not_requeued(repo):
    """#269: a runner that died after its submit checkpoint may have sent the
    application; handing the attempt to another runner would send it twice."""
    now = datetime.now(timezone.utc)
    created = _leased_with_checkpoint(repo, now)
    later = now + timedelta(seconds=120)

    # The re-queue path leaves it alone, whatever order the calls run in.
    assert repo.expire_leases(later, max_attempts=5) == 0
    escalated = repo.escalate_expired_submits(later, reason="check the employer site")

    assert [a.id for a in escalated] == [created.id]
    stored = repo.get(created.id)
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.escalation_reason == "check the employer site"
    assert stored.escalated_fields == []
    assert stored.evidence[SUBMIT_CLICKED_KEY] is True
    assert stored.evidence[SUBMIT_INTENT_KEY]
    assert stored.lease_expires_at is None
    assert stored.attempt_no == 1
    # And nobody can claim it.
    assert repo.lease("runner-b", capacity=5, lease_seconds=60, now=later) == []


def test_escalate_expired_submits_ignores_live_and_unmarked_leases(repo):
    now = datetime.now(timezone.utc)
    _leased_with_checkpoint(repo, now)
    # Lease still live: nothing to escalate yet.
    assert repo.escalate_expired_submits(now + timedelta(seconds=10), reason="r") == []

    plain = repo.create(_attempt())
    repo.lease("runner-b", capacity=1, lease_seconds=60, now=now)
    later = now + timedelta(seconds=120)
    escalated = repo.escalate_expired_submits(later, reason="r")
    assert plain.id not in [a.id for a in escalated]
    assert repo.expire_leases(later, max_attempts=5) == 1
    assert repo.get(plain.id).status is SubmissionStatus.QUEUED


def test_renew_lease_only_touches_a_held_lease(repo):
    """#275: the heartbeat write is conditional and writes only the expiry."""
    created = repo.create(_attempt())
    now = datetime.now(timezone.utc)
    later = now + timedelta(seconds=600)
    assert repo.renew_lease(created.id, lease_token="t", lease_expires_at=later) is None  # queued

    [leased] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=now)
    token = leased.lease_token
    # Not the caller's lease (#277): refused, nothing written.
    assert repo.renew_lease(created.id, lease_token="other", lease_expires_at=later) is None
    assert repo.renew_lease(created.id, lease_token=None, lease_expires_at=later) is None
    assert repo.get(created.id) == leased
    renewed = repo.renew_lease(created.id, lease_token=token, lease_expires_at=later)
    assert renewed.lease_expires_at.replace(tzinfo=timezone.utc) == later
    assert renewed.status is SubmissionStatus.CLAIMED
    assert renewed.runner_id == "runner-a"

    escalated = repo.update(renewed.model_copy(update={"status": SubmissionStatus.ESCALATED}))
    assert (
        repo.renew_lease(created.id, lease_token=token, lease_expires_at=later + timedelta(hours=1))
        is None
    )
    assert repo.get(created.id) == escalated
    assert repo.renew_lease(uuid.uuid4(), lease_token=token, lease_expires_at=later) is None


def test_update_if_status_writes_only_from_an_allowed_status(repo):
    """#275 follow-up: a decision taken on an earlier read must not land on a
    row that moved in between."""
    created = repo.create(_attempt())
    leased = frozenset({SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS})
    escalate = created.model_copy(
        update={"status": SubmissionStatus.ESCALATED, "escalation_reason": "r"}
    )

    assert repo.update_if_status(escalate, allowed=leased, lease_token="none-yet") is None
    assert repo.get(created.id).status is SubmissionStatus.QUEUED  # still queued

    [held] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=datetime.now(timezone.utc))
    written = repo.update_if_status(escalate, allowed=leased, lease_token=held.lease_token)
    assert written.status is SubmissionStatus.ESCALATED
    assert repo.get(created.id).escalation_reason == "r"

    missing = escalate.model_copy(update={"id": uuid.uuid4()})
    assert repo.update_if_status(missing, allowed=leased, lease_token=held.lease_token) is None


def test_update_if_status_refuses_a_leased_write_without_a_token(repo):
    """Fail-closed fencing: forgetting the token must not silently skip the check."""
    created = repo.create(_attempt())
    repo.lease("runner-a", capacity=1, lease_seconds=60, now=datetime.now(timezone.utc))
    done = created.model_copy(update={"status": SubmissionStatus.SUBMITTED})
    leased = frozenset({SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS})

    with pytest.raises(ValueError, match="requires lease_token"):
        repo.update_if_status(done, allowed=leased)
    assert repo.get(created.id).status is SubmissionStatus.CLAIMED


def test_update_if_status_can_also_require_unchanged_evidence(repo):
    created = repo.create(_attempt(status=SubmissionStatus.ESCALATED, evidence={"a": 1}))
    escalated = frozenset({SubmissionStatus.ESCALATED})
    requeue = created.model_copy(update={"status": SubmissionStatus.QUEUED, "evidence": {}})

    assert repo.update_if_status(requeue, allowed=escalated, expected_evidence={"a": 2}) is None
    assert repo.get(created.id).status is SubmissionStatus.ESCALATED

    written = repo.update_if_status(requeue, allowed=escalated, expected_evidence={"a": 1})
    assert written.status is SubmissionStatus.QUEUED
    assert written.evidence == {}


# --- #277: per-lease fencing tokens ------------------------------------------


def test_every_lease_gets_a_fresh_token_even_for_the_same_runner_id(repo):
    """Two overlapping runs on one machine share a runner id, not a lease."""
    now = datetime.now(timezone.utc)
    created = repo.create(_attempt())
    [first] = repo.lease("host-runner", capacity=1, lease_seconds=60, now=now)
    assert first.lease_token

    later = now + timedelta(seconds=120)
    assert repo.expire_leases(later, max_attempts=5) == 1
    assert repo.get(created.id).lease_token is None
    [second] = repo.lease("host-runner", capacity=1, lease_seconds=60, now=later)
    assert second.lease_token
    assert second.lease_token != first.lease_token
    # The first lease's token no longer proves anything.
    assert (
        repo.renew_lease(
            created.id, lease_token=first.lease_token, lease_expires_at=later + timedelta(hours=1)
        )
        is None
    )


def test_escalating_an_expired_checkpoint_clears_the_token(repo):
    now = datetime.now(timezone.utc)
    created = _leased_with_checkpoint(repo, now)
    repo.escalate_expired_submits(now + timedelta(seconds=120), reason="r")
    assert repo.get(created.id).lease_token is None


def test_update_if_status_can_also_require_the_lease_token(repo):
    created = repo.create(_attempt())
    [leased] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=datetime.now(timezone.utc))
    allowed = frozenset({SubmissionStatus.CLAIMED, SubmissionStatus.IN_PROGRESS})
    done = leased.model_copy(update={"status": SubmissionStatus.SUBMITTED, "lease_token": None})

    assert repo.update_if_status(done, allowed=allowed, lease_token="stale") is None
    assert repo.get(created.id).status is SubmissionStatus.CLAIMED

    written = repo.update_if_status(done, allowed=allowed, lease_token=leased.lease_token)
    assert written.status is SubmissionStatus.SUBMITTED
    assert written.lease_token is None


def test_mark_abandoned_only_touches_an_unfinished_attempt(repo):
    now = datetime.now(timezone.utc)
    created = repo.create(_attempt())
    [leased] = repo.lease("runner-a", capacity=1, lease_seconds=60, now=now)
    repo.record_submit_intent(
        created.id,
        lease_token=leased.lease_token,
        now=now,
        lease_expires_at=now + timedelta(seconds=60),
    )

    abandoned = repo.mark_abandoned(created.id, now=now)
    assert abandoned.status is SubmissionStatus.ABANDONED
    assert abandoned.finished_at is not None
    assert abandoned.lease_token is None
    assert abandoned.lease_expires_at is None
    assert abandoned.evidence[SUBMIT_INTENT_KEY]  # untouched

    # Already terminal: refused, nothing written.
    assert repo.mark_abandoned(created.id, now=now + timedelta(hours=1)) is None
    submitted = repo.create(_attempt(status=SubmissionStatus.SUBMITTED))
    assert repo.mark_abandoned(submitted.id, now=now) is None
    assert repo.get(submitted.id).status is SubmissionStatus.SUBMITTED
    assert repo.mark_abandoned(uuid.uuid4(), now=now) is None
