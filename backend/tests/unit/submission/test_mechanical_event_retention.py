"""Opt-in pruning of mechanical audit-tape entries (#255)."""

import uuid
from datetime import datetime, timedelta, timezone

from hiresense.submission.domain import (
    MECHANICAL_EVENT_KINDS,
    ClickAction,
    DoneAction,
    NavigateAction,
    SubmissionAttempt,
    SubmissionEventKind,
    SubmissionService,
    SubmissionStatus,
)

_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
_TOKEN = "lease-1"


class _Repo:
    def __init__(self, boom=False):
        self.rows = {}
        self.prune_calls = []
        self.boom = boom

    def get(self, attempt_id):
        return self.rows.get(attempt_id)

    def update(self, attempt):
        self.rows[attempt.id] = attempt
        return attempt

    def update_if_status(self, attempt, *, allowed, expected_evidence=None, lease_token=None):
        current = self.rows.get(attempt.id)
        if current is None or current.status not in allowed:
            return None
        if lease_token is not None and current.lease_token != lease_token:
            return None
        self.rows[attempt.id] = attempt
        return attempt

    def prune_events_older_than(self, cutoff, kinds):
        if self.boom:
            raise RuntimeError("db down")
        self.prune_calls.append((cutoff, kinds))
        return 3


def _svc(repo, retention_days=None):
    kwargs = {} if retention_days is None else {"mechanical_event_retention_days": retention_days}
    return SubmissionService(
        repo,
        agent=None,
        answer_bank=None,
        daily_cap=10,
        lease_seconds=300,
        max_attempts=2,
        clock=lambda: _NOW,
        **kwargs,
    )


def _seed(repo):
    attempt = SubmissionAttempt(
        id=uuid.uuid4(),
        application_id=uuid.uuid4(),
        job_id="j1",
        channel="ats_form",
        target_url="https://x.test/apply",
        status=SubmissionStatus.IN_PROGRESS,
        lease_token=_TOKEN,
    )
    repo.rows[attempt.id] = attempt
    return attempt


def test_default_retention_prunes_nothing():
    repo = _Repo()
    attempt = _seed(repo)
    _svc(repo).complete(attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN)
    assert repo.prune_calls == []


def test_explicit_zero_retention_prunes_nothing():
    repo = _Repo()
    attempt = _seed(repo)
    _svc(repo, retention_days=0).complete(
        attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN
    )
    assert repo.prune_calls == []


def test_positive_retention_prunes_only_mechanical_kinds_past_the_cutoff():
    repo = _Repo()
    attempt = _seed(repo)
    _svc(repo, retention_days=30).complete(
        attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN
    )
    assert repo.prune_calls == [(_NOW - timedelta(days=30), MECHANICAL_EVENT_KINDS)]


def test_a_failed_prune_does_not_fail_the_completion():
    repo = _Repo(boom=True)
    attempt = _seed(repo)
    done = _svc(repo, retention_days=30).complete(
        attempt.id, status=SubmissionStatus.SUBMITTED, lease_token=_TOKEN
    )
    assert done.status is SubmissionStatus.SUBMITTED


def test_decision_kinds_are_never_prunable():
    kept = {
        SubmissionEventKind.FILL,
        SubmissionEventKind.CLICK,
        SubmissionEventKind.DONE,
        SubmissionEventKind.UPLOAD,
        SubmissionEventKind.LLM_DECISION,
        SubmissionEventKind.ESCALATE,
        SubmissionEventKind.SUBMIT,
        SubmissionEventKind.ERROR,
    }
    assert MECHANICAL_EVENT_KINDS.isdisjoint(kept)
    assert MECHANICAL_EVENT_KINDS == {SubmissionEventKind.NAVIGATE}


def test_click_and_done_are_recorded_under_their_own_kinds():
    # A click can tick a consent checkbox, and DONE carries the final evidence;
    # recording either as NAVIGATE would let the retention sweep delete it.
    describe = SubmissionService._describe
    assert describe(ClickAction(selector="#consent"))[0] is SubmissionEventKind.CLICK
    assert describe(DoneAction(evidence={"url": "x"}))[0] is SubmissionEventKind.DONE
    assert describe(NavigateAction(url="https://example.com"))[0] is SubmissionEventKind.NAVIGATE
