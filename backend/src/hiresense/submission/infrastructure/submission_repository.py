from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from hiresense.shared.infrastructure import SqlRepository
from hiresense.submission.domain import (
    SUBMIT_CLICKED_KEY,
    SUBMIT_INTENT_KEY,
    SubmissionAttempt,
    SubmissionEvent,
    SubmissionEventKind,
    SubmissionStatus,
)
from hiresense.submission.infrastructure.submission_attempt_orm import SubmissionAttemptOrm
from hiresense.submission.infrastructure.submission_event_orm import SubmissionEventOrm

_LEASED = (SubmissionStatus.CLAIMED.value, SubmissionStatus.IN_PROGRESS.value)


def _to_domain(row: SubmissionAttemptOrm) -> SubmissionAttempt:
    return SubmissionAttempt(
        id=row.id,
        application_id=row.application_id,
        job_id=row.job_id,
        packet_id=row.packet_id,
        channel=row.channel,
        target_url=row.target_url,
        status=SubmissionStatus(row.status),
        attempt_no=row.attempt_no,
        escalation_reason=row.escalation_reason,
        escalated_fields=list(row.escalated_fields or []),
        runner_id=row.runner_id,
        claimed_at=row.claimed_at,
        lease_expires_at=row.lease_expires_at,
        lease_token=row.lease_token,
        evidence=dict(row.evidence or {}),
        started_at=row.started_at,
        finished_at=row.finished_at,
        created_at=row.created_at,
    )


def _row_values(attempt: SubmissionAttempt) -> dict[str, Any]:
    """The mutable columns of an attempt, as written by every full update."""
    return {
        "status": attempt.status.value,
        "attempt_no": attempt.attempt_no,
        "packet_id": attempt.packet_id,
        "escalation_reason": attempt.escalation_reason,
        "escalated_fields": list(attempt.escalated_fields),
        "runner_id": attempt.runner_id,
        "claimed_at": attempt.claimed_at,
        "lease_expires_at": attempt.lease_expires_at,
        "lease_token": attempt.lease_token,
        "evidence": dict(attempt.evidence),
        "started_at": attempt.started_at,
        "finished_at": attempt.finished_at,
    }


def _event_to_domain(row: SubmissionEventOrm) -> SubmissionEvent:
    return SubmissionEvent(
        id=row.id,
        attempt_id=row.attempt_id,
        seq=row.seq,
        kind=SubmissionEventKind(row.kind),
        payload=dict(row.payload or {}),
        created_at=row.created_at,
    )


def _new_orm(attempt: SubmissionAttempt) -> SubmissionAttemptOrm:
    return SubmissionAttemptOrm(
        application_id=attempt.application_id,
        job_id=attempt.job_id,
        packet_id=attempt.packet_id,
        channel=attempt.channel,
        target_url=attempt.target_url,
        status=attempt.status.value,
        attempt_no=attempt.attempt_no,
        escalation_reason=attempt.escalation_reason,
        escalated_fields=list(attempt.escalated_fields),
        runner_id=attempt.runner_id,
        claimed_at=attempt.claimed_at,
        lease_expires_at=attempt.lease_expires_at,
        lease_token=attempt.lease_token,
        evidence=dict(attempt.evidence),
        started_at=attempt.started_at,
        finished_at=attempt.finished_at,
    )


class SubmissionRepositoryImpl(SqlRepository):
    def create(self, attempt: SubmissionAttempt) -> SubmissionAttempt:
        return self._insert(_new_orm(attempt), _to_domain)

    def get(self, attempt_id: uuid.UUID) -> SubmissionAttempt | None:
        return self._get_by_pk(SubmissionAttemptOrm, attempt_id, _to_domain)

    def list(
        self, status: SubmissionStatus | None = None, limit: int = 50
    ) -> list[SubmissionAttempt]:
        stmt = select(SubmissionAttemptOrm)
        if status is not None:
            stmt = stmt.where(SubmissionAttemptOrm.status == status.value)
        stmt = stmt.order_by(SubmissionAttemptOrm.created_at.desc()).limit(limit)
        return self._select_all(stmt, _to_domain)

    def update(self, attempt: SubmissionAttempt) -> SubmissionAttempt:
        updated = self._update_by_pk(
            SubmissionAttemptOrm, attempt.id, _row_values(attempt), _to_domain
        )
        if updated is None:  # pragma: no cover - callers always hold a live row
            raise RuntimeError(f"submission attempt {attempt.id} vanished before update")
        return updated

    def update_if_status(
        self,
        attempt: SubmissionAttempt,
        *,
        allowed: frozenset[SubmissionStatus],
        expected_evidence: dict[str, Any] | None = None,
        lease_token: str | None = None,
    ) -> SubmissionAttempt | None:
        """Write `attempt` only if the stored row's status is still in `allowed`
        (and, when given, its evidence still equals `expected_evidence` and its
        lease token still equals `lease_token`).

        The check and the write share one locked read, so a decision taken on
        an earlier read (resume an escalated attempt, escalate a leased one)
        cannot land on a row that a human or the sweep moved in between.
        None when the row no longer matches, or is gone.

        Fail-closed: a write that targets a leased status (claimed/in_progress)
        must name the lease token it holds. Omitting it would let a fenced-out
        runner's write land (#277), so it is a programming error, not a no-op.
        """
        if lease_token is None and any(s.value in _LEASED for s in allowed):
            raise ValueError("update_if_status on a leased status requires lease_token")
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm)
                .where(SubmissionAttemptOrm.id == attempt.id)
                .where(SubmissionAttemptOrm.status.in_([s.value for s in allowed]))
                .with_for_update()
            )
            row = session.scalars(stmt).first()
            if row is None:
                return None
            if expected_evidence is not None and dict(row.evidence or {}) != expected_evidence:
                return None
            if lease_token is not None and row.lease_token != lease_token:
                return None
            for column, value in _row_values(attempt).items():
                setattr(row, column, value)
            session.commit()
            return _to_domain(row)

    def has_live_attempt(self, application_id: uuid.UUID) -> bool:
        terminal = [s.value for s in SubmissionStatus.terminal()]
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm.id)
                .where(SubmissionAttemptOrm.application_id == application_id)
                .where(SubmissionAttemptOrm.status.not_in(terminal))
                .limit(1)
            )
            return session.scalars(stmt).first() is not None

    def count_created_since(self, since: datetime) -> int:
        with self._session_factory() as session:
            stmt = select(func.count(SubmissionAttemptOrm.id)).where(
                SubmissionAttemptOrm.created_at >= since
            )
            return int(session.scalars(stmt).one())

    def lease(
        self, runner_id: str, capacity: int, lease_seconds: int, now: datetime
    ) -> list[SubmissionAttempt]:
        """Claim up to `capacity` queued attempts in one transaction.

        The select-then-update runs inside a single session so two runners
        polling at the same moment cannot both claim the same row. Each claim
        gets a fresh fencing token (#277), even for the same `runner_id`: two
        overlapping runs on one machine share a runner id, not a lease.
        """
        if capacity <= 0:
            return []
        expires = now + timedelta(seconds=lease_seconds)
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm)
                .where(SubmissionAttemptOrm.status == SubmissionStatus.QUEUED.value)
                .order_by(SubmissionAttemptOrm.created_at.asc())
                .limit(capacity)
                .with_for_update(skip_locked=True)
            )
            rows = list(session.scalars(stmt).all())
            for row in rows:
                row.status = SubmissionStatus.CLAIMED.value
                row.runner_id = runner_id
                row.claimed_at = now
                row.lease_expires_at = expires
                row.lease_token = uuid.uuid4().hex
                if row.started_at is None:
                    row.started_at = now
            session.commit()
            return [_to_domain(session.get(SubmissionAttemptOrm, row.id)) for row in rows]

    def _expired_leases(self, session: Session, now: datetime) -> list[SubmissionAttemptOrm]:
        """Leased rows whose lease ran out, locked against a concurrent
        checkpoint write (`record_submit_intent`) on databases that lock."""
        stmt = (
            select(SubmissionAttemptOrm)
            .where(SubmissionAttemptOrm.status.in_(_LEASED))
            .where(SubmissionAttemptOrm.lease_expires_at.is_not(None))
            .where(SubmissionAttemptOrm.lease_expires_at < now)
            .with_for_update(skip_locked=True)
        )
        return list(session.scalars(stmt).all())

    def expire_leases(self, now: datetime, max_attempts: int) -> int:
        """Return abandoned leases to the queue, or fail them once exhausted.

        An attempt carrying the submit checkpoint is skipped, whatever else is
        true of it: its runner may have clicked submit, and re-queuing it would
        submit the application twice. `escalate_expired_submits` owns those.
        """
        with self._session_factory() as session:
            rows = [
                row
                for row in self._expired_leases(session, now)
                if not (row.evidence or {}).get(SUBMIT_INTENT_KEY)
            ]
            for row in rows:
                row.runner_id = None
                row.claimed_at = None
                row.lease_expires_at = None
                row.lease_token = None
                if row.attempt_no >= max_attempts:
                    row.status = SubmissionStatus.FAILED.value
                    row.finished_at = now
                    row.escalation_reason = (
                        f"The runner stopped responding {row.attempt_no} times; giving up"
                    )
                else:
                    row.status = SubmissionStatus.QUEUED.value
                    row.attempt_no = row.attempt_no + 1
            session.commit()
            return len(rows)

    def escalate_expired_submits(self, now: datetime, *, reason: str) -> list[SubmissionAttempt]:
        """Escalate expired leases whose runner recorded the submit checkpoint."""
        with self._session_factory() as session:
            rows = [
                row
                for row in self._expired_leases(session, now)
                if (row.evidence or {}).get(SUBMIT_INTENT_KEY)
            ]
            for row in rows:
                row.status = SubmissionStatus.ESCALATED.value
                row.escalation_reason = reason
                row.escalated_fields = []
                row.evidence = {**(row.evidence or {}), SUBMIT_CLICKED_KEY: True}
                row.runner_id = None
                row.lease_expires_at = None
                row.lease_token = None
                row.finished_at = now
            session.commit()
            return [_to_domain(row) for row in rows]

    def record_submit_intent(
        self,
        attempt_id: uuid.UUID,
        *,
        lease_token: str | None,
        now: datetime,
        lease_expires_at: datetime,
    ) -> SubmissionAttempt | None:
        """Stamp the submit checkpoint, only under the caller's live lease.

        The lease check and the write share one locked read, so the lease
        sweep cannot re-queue the attempt in between: either the sweep sees
        the checkpoint, or this call sees the expired lease and refuses. The
        fencing token is part of that read, so a runner whose lease was swept
        and re-issued to another runner is refused too (#277).
        """
        if not lease_token:
            return None
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm)
                .where(SubmissionAttemptOrm.id == attempt_id)
                .where(SubmissionAttemptOrm.status.in_(_LEASED))
                .where(SubmissionAttemptOrm.lease_token == lease_token)
                .where(SubmissionAttemptOrm.lease_expires_at.is_not(None))
                .where(SubmissionAttemptOrm.lease_expires_at >= now)
                .with_for_update()
            )
            row = session.scalars(stmt).first()
            if row is None:
                return None
            row.evidence = {**(row.evidence or {}), SUBMIT_INTENT_KEY: now.isoformat()}
            row.lease_expires_at = lease_expires_at
            session.commit()
            return _to_domain(row)

    def mark_abandoned(self, attempt_id: uuid.UUID, *, now: datetime) -> SubmissionAttempt | None:
        """A human's abandon, as one conditional write.

        The terminal-status check and the write share one locked read, and
        only the status, the finish time and the lease are written: a runner
        finishing the attempt at the same moment either lands first (and the
        abandon is refused) or finds it abandoned (and its report is refused).
        """
        terminal = [s.value for s in SubmissionStatus.terminal()]
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm)
                .where(SubmissionAttemptOrm.id == attempt_id)
                .where(SubmissionAttemptOrm.status.not_in(terminal))
                .with_for_update()
            )
            row = session.scalars(stmt).first()
            if row is None:
                return None
            row.status = SubmissionStatus.ABANDONED.value
            row.finished_at = now
            row.lease_expires_at = None
            row.lease_token = None
            session.commit()
            return _to_domain(row)

    def renew_lease(
        self, attempt_id: uuid.UUID, *, lease_token: str | None, lease_expires_at: datetime
    ) -> SubmissionAttempt | None:
        """A heartbeat: extend the lease of an attempt the caller still holds.

        The status and fencing-token checks and the write share one locked
        read, and only the expiry is written, so a heartbeat racing a resume or
        an abandon can neither overwrite the new status nor stretch a lease
        that is gone -- or that now belongs to another runner (#277).
        """
        if not lease_token:
            return None
        with self._session_factory() as session:
            stmt = (
                select(SubmissionAttemptOrm)
                .where(SubmissionAttemptOrm.id == attempt_id)
                .where(SubmissionAttemptOrm.status.in_(_LEASED))
                .where(SubmissionAttemptOrm.lease_token == lease_token)
                .with_for_update()
            )
            row = session.scalars(stmt).first()
            if row is None:
                return None
            row.lease_expires_at = lease_expires_at
            session.commit()
            return _to_domain(row)

    def append_event(self, event: SubmissionEvent) -> SubmissionEvent:
        row = SubmissionEventOrm(
            attempt_id=event.attempt_id,
            seq=event.seq,
            kind=event.kind.value,
            payload=dict(event.payload),
        )
        return self._insert(row, _event_to_domain)

    def events(self, attempt_id: uuid.UUID) -> list[SubmissionEvent]:
        stmt = (
            select(SubmissionEventOrm)
            .where(SubmissionEventOrm.attempt_id == attempt_id)
            .order_by(SubmissionEventOrm.seq.asc())
        )
        return self._select_all(stmt, _event_to_domain)

    def next_seq(self, attempt_id: uuid.UUID) -> int:
        with self._session_factory() as session:
            stmt = select(func.max(SubmissionEventOrm.seq)).where(
                SubmissionEventOrm.attempt_id == attempt_id
            )
            current = session.scalars(stmt).one()
            return 0 if current is None else int(current) + 1

    def prune_events_older_than(
        self, cutoff: datetime, kinds: frozenset[SubmissionEventKind]
    ) -> int:
        """Delete tape entries of the given kinds created before `cutoff`.

        The caller decides which kinds are safe to drop; an empty set deletes
        nothing rather than everything.
        """
        if not kinds:
            return 0
        with self._session_factory() as session:
            result = session.execute(
                delete(SubmissionEventOrm)
                .where(SubmissionEventOrm.created_at < cutoff)
                .where(SubmissionEventOrm.kind.in_([k.value for k in kinds]))
            )
            session.commit()
            return int(result.rowcount or 0)
