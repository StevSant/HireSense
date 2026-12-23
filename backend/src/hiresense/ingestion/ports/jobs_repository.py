from __future__ import annotations

import dataclasses
from datetime import datetime
from typing import TYPE_CHECKING, Any, Protocol

from hiresense.ingestion.domain.models import NormalizedJob

if TYPE_CHECKING:
    from hiresense.ingestion.domain.job_list_criteria import JobListCriteria
    from hiresense.ingestion.domain.upsert_result import UpsertResult


@dataclasses.dataclass(frozen=True)
class ScoreUpdate:
    """Immutable value object carrying a single job's score update payload.

    Both fields accept None to allow partial updates where only one signal
    is available (e.g. skill-only fallback when semantic scoring is skipped).
    """

    job_id: str
    match_score: float | None
    semantic_score: float | None


@dataclasses.dataclass(frozen=True)
class QualityUpdate:
    """Immutable value object carrying a single job's quality classification."""

    job_id: str
    quality: str
    quality_reason: str | None


@dataclasses.dataclass(frozen=True)
class UpsertOutcome:
    """Result of one job inside a bulk_upsert call.

    `job` carries the RESOLVED id: when the identity already existed, the
    stored row's id replaces the caller's freshly generated one (absorbing the
    old get_id_by_identity pre-lookup).

    `changed_fields` is the old-vs-new diff for UPDATED outcomes and empty for
    every other result. It is captured here because _apply_to_row is the only
    place both states are in scope; discarding it there is what made job
    history impossible to reconstruct after the fact.
    """

    job: NormalizedJob
    result: "UpsertResult"
    changed_fields: dict[str, Any] = dataclasses.field(default_factory=dict)


class JobsRepositoryPort(Protocol):
    def upsert(self, job: NormalizedJob) -> "UpsertResult":
        """Insert, update-in-place (preserving id), reopen, or no-op a job,
        keyed on stable identity `(bucket, source, identity_key)`."""
        ...

    def get_id_by_identity(self, source: str, job: NormalizedJob) -> str | None:
        """Stored row id for this job's identity, or None if absent."""
        ...

    def bulk_upsert(self, jobs: list[NormalizedJob]) -> list["UpsertOutcome"]:
        """Upsert a batch of jobs, preserving upsert()'s per-job semantics.

        Returns one outcome per input job, in order, with the resolved row id
        on each outcome's job. SQL implementations MUST do one bulk identity
        lookup + one commit for the whole batch (not 2 queries per job);
        in-batch duplicate identities resolve against the earlier row.
        """
        ...

    def mark_closed(self, job_ids: list[str]) -> None:
        """Mark the given rows closed (status=closed, closed_at=now)."""
        ...

    def close_expired(self, now: datetime) -> list[str]:
        """Close open jobs whose source-declared expiry_date has passed
        (status=closed, closed_at=now). Returns ids closed so the caller can
        evict their vector-store entries. The closure path for sources whose
        public pages block URL probes (e.g. Himalayas)."""
        ...

    def bump_missed_and_close(
        self, source: str, seen_identity_keys: set[str], threshold: int
    ) -> list[str]:
        """Disappearance rule for snapshot sources: increment missed_count for
        open jobs of `source` not in `seen_identity_keys`, close those reaching
        `threshold`, reset the seen ones. Returns ids closed this run."""
        ...

    def find_open_stale(self, sources: list[str], limit: int) -> list[NormalizedJob]:
        """Open jobs of the given sources, oldest-checked first, capped at
        `limit` — the URL-probe revalidation sweep's work queue."""
        ...

    def mark_checked(self, job_ids: list[str]) -> None:
        """Stamp last_checked_at=now on the given rows (post-probe)."""
        ...

    def has_any(self) -> bool:
        """Whether this bucket holds at least one job, open or closed."""
        ...

    def list_all(self) -> list[NormalizedJob]: ...

    def list_filtered(self, criteria: "JobListCriteria") -> list[NormalizedJob]:
        """Jobs matching the cheap selective predicates in `criteria`.

        SQL implementations push these into the WHERE clause so unfiltered
        rows never leave the database; in-memory implementations apply
        criteria.matches(). Ordering is unspecified (callers re-sort).
        """
        ...

    def list_since(self, cutoff: datetime, *, status: str = "open") -> list[NormalizedJob]:
        """Jobs first fetched at or after `cutoff` with the given status, newest
        first — the auto-hunt digest's "what is new since my last run" query.

        Ordering is part of the contract here (unlike `list_filtered`): callers
        take a top-N slice from the head.
        """
        ...

    def get_by_id(self, job_id: str) -> NormalizedJob | None: ...

    def get_by_ids(self, job_ids: list[str]) -> dict[str, NormalizedJob]:
        """Batch lookup: fetch every requested job in a single query.

        Returns a ``{job_id: job}`` map containing only the ids that exist
        (unknown ids are omitted, never raised). An empty input is a no-op that
        returns ``{}`` without touching the store.
        """
        ...

    def update_scores(
        self,
        job_id: str,
        match_score: float | None,
        semantic_score: float | None,
    ) -> None: ...

    def bulk_update_scores(self, updates: list[ScoreUpdate]) -> None:
        """Persist score updates for multiple jobs in a single batched write.

        Unknown IDs are silently ignored. An empty list is a no-op.
        SQL implementations MUST use a single executemany bulk UPDATE keyed by
        primary key (one session, one commit) — never N individual UPDATE
        statements. In-memory implementations iterate the dict in a single pass.
        """
        ...

    def bulk_update_quality(self, updates: list["QualityUpdate"]) -> None:
        """Persist quality classifications for multiple jobs in one batched write.

        Single executemany bulk UPDATE keyed by primary key (one session, one
        commit). Unknown IDs are ignored; an empty list is a no-op.
        """
        ...

    def prune_older_than(self, cutoff: datetime) -> list[str]:
        """Delete rows with fetched_at < cutoff. Returns the deleted ids so the
        caller can evict their vector-store entries (no FK cascade)."""
        ...
