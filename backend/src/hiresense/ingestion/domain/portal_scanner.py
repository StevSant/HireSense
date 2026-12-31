from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel

from hiresense.ingestion.domain.application_classifier import classify_application
from hiresense.ingestion.domain.identity import identity_key
from hiresense.ingestion.domain.job_closure_reason import JobClosureReason
from hiresense.ingestion.domain.job_history_recorder import JobHistoryRecorder
from hiresense.ingestion.domain.job_list_criteria import JobListCriteria
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.normalizer import JobNormalizer
from hiresense.ingestion.domain.portal_config import PortalEntry, PortalsConfig
from hiresense.ingestion.domain.split_by_posting_age import split_by_posting_age
from hiresense.ingestion.domain.upsert_result import UpsertResult
from hiresense.ingestion.domain.work_authorization_facts import add_work_authorization_facts
from hiresense.ingestion.ports import JobsRepositoryPort
from hiresense.ingestion.ports.jobs_repository import ScoreUpdate
from hiresense.shared.kernel.events import JobsIngestedEvent

logger = logging.getLogger(__name__)


class ScanFilters(BaseModel):
    categories: list[str] = []
    companies: list[str] = []
    keyword: str | None = None


class ScanError(BaseModel):
    portal: str
    platform: str
    error: str


class ScanResult(BaseModel):
    total_fetched: int
    new: int
    duplicates: int
    jobs: list[NormalizedJob]
    errors: list[ScanError]


class PortalScanner:
    def __init__(
        self,
        config: PortalsConfig,
        adapters: dict[str, Any],
        normalizers: dict[str, JobNormalizer],
        event_bus: Any,
        repository: JobsRepositoryPort,
        retention_days: int | None = None,
        indexer: Any | None = None,
        closure_miss_threshold: int = 2,
        history: JobHistoryRecorder | None = None,
        history_retention_days: int | None = None,
        source_concurrency: int = 8,
        max_job_age_days: int = 0,
    ) -> None:
        self._config = config
        self._adapters = adapters
        self._normalizers = normalizers
        self._event_bus = event_bus
        self._repository: JobsRepositoryPort = repository
        self._retention_days = retention_days
        self._indexer = indexer
        self._closure_miss_threshold = closure_miss_threshold
        # None in tests and bare apps: every call site below is guarded, so a
        # missing recorder degrades to "no history", never to an error.
        self._history = history
        self._history_retention_days = history_retention_days
        self._source_concurrency = max(1, source_concurrency)
        # Listings posted longer ago than this are never saved. 0 disables.
        self._max_job_age_days = max_job_age_days

    def list_jobs(self, criteria: JobListCriteria | None = None) -> list[NormalizedJob]:
        """Full corpus, or — given criteria — only rows matching the cheap
        selective predicates (filtered DB-side by the SQL repository)."""
        if criteria is None:
            return self._repository.list_all()
        return self._repository.list_filtered(criteria)

    def get_job_by_id(self, job_id: str) -> NormalizedJob | None:
        return self._repository.get_by_id(job_id)

    def persist_scores(
        self,
        job_id: str,
        match_score: float | None,
        semantic_score: float | None,
    ) -> None:
        self._repository.update_scores(job_id, match_score, semantic_score)

    def persist_scores_batch(self, updates: list[ScoreUpdate]) -> None:
        """Persist score updates for multiple jobs in a single batched write.

        Delegates directly to repo.bulk_update_scores so the call site
        executes one I/O round-trip regardless of corpus size.
        """
        self._repository.bulk_update_scores(updates)

    def _filter_portals(self, filters: ScanFilters) -> list[PortalEntry]:
        portals = self._config.portals
        portals = [p for p in portals if p.enabled]

        if filters.categories:
            filter_set = set(filters.categories)
            portals = [p for p in portals if filter_set & set(p.categories)]

        if filters.companies:
            company_set = set(filters.companies)
            portals = [p for p in portals if p.name in company_set]

        return portals

    async def _fetch_portal(
        self, portal: PortalEntry, semaphore: asyncio.Semaphore
    ) -> tuple[PortalEntry, Any, Any, str, str, list[Any]] | ScanError | None:
        """Fetch one portal while allowing other portal requests to proceed."""
        adapter = self._adapters.get(portal.platform)
        effective_platform = (
            adapter.detect_platform(portal)
            if adapter is not None and hasattr(adapter, "detect_platform")
            else portal.platform
        )
        normalizer = self._normalizers.get(effective_platform)

        if adapter is None:
            logger.warning("No adapter for platform: %s", portal.platform)
            return None
        if normalizer is None:
            logger.warning("No normalizer for platform: %s", effective_platform)
            return None

        source_type = adapter.source_type().value if hasattr(adapter, "source_type") else "api"
        if portal.platform == "auto":
            source_type = "scraper" if effective_platform == "scraper" else "api"

        try:
            async with semaphore:
                if hasattr(adapter, "fetch_portal"):
                    raw_jobs = await adapter.fetch_portal(portal)
                else:
                    raw_jobs = await adapter.fetch_jobs(portal.board_id, portal.name)
        except Exception as exc:
            return ScanError(portal=portal.name, platform=effective_platform, error=str(exc))

        return portal, adapter, normalizer, effective_platform, source_type, raw_jobs

    @staticmethod
    def _normalize(
        raw: Any,
        portal: PortalEntry,
        normalizer: Any,
        effective_platform: str,
        source_type: str,
    ) -> NormalizedJob:
        normalized_data = add_work_authorization_facts(normalizer.normalize(raw))
        classification = classify_application(
            normalized_data.get("url"), platform=effective_platform
        )
        return NormalizedJob(
            id=str(uuid.uuid4()),
            source=portal.name,
            source_type=source_type,
            source_id=raw.source_id,
            platform=effective_platform,
            categories=list(portal.categories),
            apply_url=classification.apply_url,
            application_method=classification.application_method,
            ats_type=classification.ats_type,
            **normalized_data,
        )

    async def _prune_expired(self) -> None:
        await self._prune_jobs()
        await self._prune_history()

    async def _prune_history(self) -> None:
        if self._history is None or not self._history_retention_days:
            return
        cutoff = datetime.now(timezone.utc) - timedelta(days=self._history_retention_days)
        await asyncio.to_thread(self._history.prune, cutoff)

    async def _prune_jobs(self) -> None:
        if not self._retention_days or self._retention_days <= 0:
            return
        cutoff = datetime.now(timezone.utc) - timedelta(days=self._retention_days)
        try:
            removed_ids = await asyncio.to_thread(self._repository.prune_older_than, cutoff)
        except Exception:
            logger.exception("Job pruning failed")
            return
        if removed_ids:
            logger.info("Pruned %d portal jobs older than %s", len(removed_ids), cutoff.isoformat())
            if self._indexer is not None:
                try:
                    await self._indexer.remove(removed_ids)  # evict orphan vectors
                except Exception:
                    logger.exception("Failed to evict pruned job vectors")

    async def scan(self, filters: ScanFilters) -> ScanResult:
        """Scan the configured portals, recording the pass in the audit trail.

        A portal scan runs the same lifecycle as a board fetch — upsert,
        snapshot closure, pruning — so it opens and closes its own run row. The
        'portal_scan' trigger is what tells the two apart on the runs page.
        """
        run_id: str | None = None
        completed = False
        if self._history is not None:
            run_id = await asyncio.to_thread(self._history.start_run, "portal_scan")
            if run_id is None:
                # The scan still runs, but its events land with run_id=NULL —
                # unattributable, and on run-scoped queries indistinguishable
                # from a URL-probe sweep closure.
                logger.warning(
                    "Portal scan run header could not be opened; "
                    "this scan's history will be recorded without a run id"
                )
        try:
            result = await self._scan(filters, run_id)
            completed = True
            return result
        finally:
            if self._history is not None and run_id is not None:
                await asyncio.to_thread(
                    self._history.finish_run,
                    run_id,
                    "completed" if completed else "failed",
                )

    async def _scan(self, filters: ScanFilters, run_id: str | None) -> ScanResult:
        await self._prune_expired()

        portals = self._filter_portals(filters)
        new_jobs: list[NormalizedJob] = []
        errors: list[ScanError] = []
        total_fetched = 0
        total_too_old = 0

        fetch_semaphore = asyncio.Semaphore(self._source_concurrency)
        fetched_portals = await asyncio.gather(
            *(self._fetch_portal(portal, fetch_semaphore) for portal in portals)
        )

        # Keep persistence serial and deterministic; only the external portal
        # requests above run concurrently.
        for fetched in fetched_portals:
            if isinstance(fetched, ScanError):
                errors.append(fetched)
                continue
            if fetched is None:
                continue
            portal, adapter, normalizer, effective_platform, source_type, raw_jobs = fetched

            normalized: list[NormalizedJob] = []
            skipped: list[Any] = []
            first_skip_error = ""
            for raw in raw_jobs:
                total_fetched += 1
                try:
                    job = self._normalize(raw, portal, normalizer, effective_platform, source_type)
                except Exception as exc:
                    # One posting the job model rejects must not cost us every
                    # portal still waiting behind this one.
                    skipped.append(raw)
                    first_skip_error = first_skip_error or str(exc)
                    continue
                if filters.keyword:
                    kw = filters.keyword.lower()
                    if kw not in job.title.lower() and kw not in job.description.lower():
                        continue
                normalized.append(job)

            if skipped:
                message = (
                    f"Skipped {len(skipped)} of {len(raw_jobs)} malformed posting(s): "
                    f"{first_skip_error}"
                )
                logger.warning("Portal %s: %s", portal.name, message)
                errors.append(
                    ScanError(portal=portal.name, platform=effective_platform, error=message)
                )

            normalized, too_old = split_by_posting_age(normalized, self._max_job_age_days)
            total_too_old += len(too_old)
            if too_old:
                logger.info(
                    "Skipped %d listing(s) from portal %s posted over %d days ago",
                    len(too_old),
                    portal.name,
                    self._max_job_age_days,
                )

            # One bulk identity lookup + one commit per portal (was 2 queries
            # per job). Outcomes carry the resolved ids.
            outcomes = await asyncio.to_thread(self._repository.bulk_upsert, normalized)
            # Skipped postings (malformed or too old) are still on the board, so they
            # must not count as missing. A malformed one without an id cannot be
            # recognized: skip closure then.
            seen_keys = {identity_key(job) for job in [*(o.job for o in outcomes), *too_old]} | {
                identity_key(NormalizedJob.model_construct(source_id=raw.source_id))
                for raw in skipped
                if raw.source_id
            }
            is_complete_snapshot = not filters.keyword and all(raw.source_id for raw in skipped)
            touched: list[NormalizedJob] = []
            for outcome in outcomes:
                if outcome.result in (
                    UpsertResult.INSERTED,
                    UpsertResult.UPDATED,
                    UpsertResult.REOPENED,
                ):
                    touched.append(outcome.job)
                    if outcome.result == UpsertResult.INSERTED:
                        new_jobs.append(outcome.job)

            if self._history is not None:
                await asyncio.to_thread(self._history.record_outcomes, run_id, outcomes)

            if touched and self._indexer is not None:
                await self._indexer.index(touched)

            # Disappearance closure: snapshot portals only, and never during a
            # keyword-filtered scan (that is not a complete snapshot of the board).
            if adapter.supports_snapshot_closure() and is_complete_snapshot:
                closed_ids = await asyncio.to_thread(
                    self._repository.bump_missed_and_close,
                    portal.name,
                    seen_keys,
                    self._closure_miss_threshold,
                )
                if closed_ids and self._indexer is not None:
                    await self._indexer.remove(closed_ids)
                if closed_ids and self._history is not None:
                    await asyncio.to_thread(
                        self._history.record_closures,
                        closed_ids,
                        JobClosureReason.SNAPSHOT_DISAPPEARANCE,
                        run_id,
                    )

        duplicates = total_fetched - total_too_old - len(new_jobs)

        if new_jobs:
            event = JobsIngestedEvent(
                job_ids=[j.id for j in new_jobs],
                source="portal_scan",
            )
            await self._event_bus.publish(event)

        return ScanResult(
            total_fetched=total_fetched,
            new=len(new_jobs),
            duplicates=duplicates,
            jobs=new_jobs,
            errors=errors,
        )
