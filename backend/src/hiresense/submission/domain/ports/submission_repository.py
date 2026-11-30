from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Protocol

from hiresense.submission.domain.submission_attempt import SubmissionAttempt
from hiresense.submission.domain.submission_event import SubmissionEvent
from hiresense.submission.domain.submission_event_kind import SubmissionEventKind
from hiresense.submission.domain.submission_status import SubmissionStatus


class SubmissionRepository(Protocol):
    """Persistence for submission attempts and their audit tape."""

    def create(self, attempt: SubmissionAttempt) -> SubmissionAttempt: ...

    def get(self, attempt_id: uuid.UUID) -> SubmissionAttempt | None: ...

    def list(
        self, status: SubmissionStatus | None = None, limit: int = 50
    ) -> list[SubmissionAttempt]: ...

    def update(self, attempt: SubmissionAttempt) -> SubmissionAttempt: ...

    def update_if_status(
        self,
        attempt: SubmissionAttempt,
        *,
        allowed: frozenset[SubmissionStatus],
        expected_evidence: dict[str, Any] | None = None,
        lease_token: str | None = None,
    ) -> SubmissionAttempt | None:
        """Atomically write `attempt` only if the stored status is still in
        `allowed` and, when given, the stored evidence still equals
        `expected_evidence` and the stored lease token still equals
        `lease_token` (one locked read-check-write). None otherwise, or when
        the attempt does not exist. Raises ValueError when `allowed` includes a
        leased status but no `lease_token` is given (fail-closed fencing)."""
        ...

    def has_live_attempt(self, application_id: uuid.UUID) -> bool: ...

    def count_created_since(self, since: datetime) -> int: ...

    def lease(
        self, runner_id: str, capacity: int, lease_seconds: int, now: datetime
    ) -> list[SubmissionAttempt]:
        """Claim queued attempts, giving each a fresh `lease_token`."""
        ...

    def expire_leases(self, now: datetime, max_attempts: int) -> int:
        """Re-queue (or fail) expired leases, clearing their lease tokens.
        Never touches an attempt that carries the submit checkpoint."""
        ...

    def record_submit_intent(
        self,
        attempt_id: uuid.UUID,
        *,
        lease_token: str | None,
        now: datetime,
        lease_expires_at: datetime,
    ) -> SubmissionAttempt | None:
        """Atomically stamp the submit checkpoint and renew the lease, only if
        the attempt is claimed or in progress, its lease has not expired and
        its lease token equals `lease_token`. None when that does not hold, or
        the token is missing, or the attempt does not exist."""
        ...

    def renew_lease(
        self, attempt_id: uuid.UUID, *, lease_token: str | None, lease_expires_at: datetime
    ) -> SubmissionAttempt | None:
        """Atomically move the lease expiry, only if the attempt is claimed or
        in progress and its lease token equals `lease_token`. Touches nothing
        else. None when that does not hold, or the token is missing, or the
        attempt does not exist."""
        ...

    def mark_abandoned(self, attempt_id: uuid.UUID, *, now: datetime) -> SubmissionAttempt | None:
        """Atomically abandon the attempt, only if it has not finished
        (not submitted, failed or abandoned). Writes the status, the finish
        time and clears the lease (expiry and token); nothing else. None when
        it already finished, or does not exist."""
        ...

    def escalate_expired_submits(self, now: datetime, *, reason: str) -> list[SubmissionAttempt]:
        """Escalate every expired lease that carries the submit checkpoint,
        marking it `submit_clicked` and clearing its lease token. Returns the
        escalated attempts."""
        ...

    def append_event(self, event: SubmissionEvent) -> SubmissionEvent: ...

    def events(self, attempt_id: uuid.UUID) -> list[SubmissionEvent]: ...

    def next_seq(self, attempt_id: uuid.UUID) -> int: ...

    def prune_events_older_than(
        self, cutoff: datetime, kinds: frozenset[SubmissionEventKind]
    ) -> int: ...
