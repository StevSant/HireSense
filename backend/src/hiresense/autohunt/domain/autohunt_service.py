from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from hiresense.autohunt.domain.digest import Digest
from hiresense.autohunt.domain.digest_entry import DigestEntry
from hiresense.ingestion.domain.job_list_criteria import JobListCriteria
from hiresense.ingestion.domain.job_scorer import score_job_against_skills
from hiresense.ingestion.domain.oldest_posted_cutoff import oldest_posted_cutoff
from hiresense.shared.kernel import build_skill_set
from hiresense.shared.observability import get_domain_metrics

if TYPE_CHECKING:
    # Annotation-only. Importing DigestRepositoryPort at runtime would cycle:
    # autohunt.ports.repository imports the autohunt.domain package, whose
    # __init__ imports this module.
    from hiresense.autohunt.ports.repository import DigestRepositoryPort
    from hiresense.ingestion.ports.jobs_repository import JobsRepositoryPort

logger = logging.getLogger(__name__)


class AutoHuntService:
    """Orchestrates one auto-hunt run: new-since jobs → taste-rank → floor →
    top-N → persist a Digest. Pure orchestration over injected ports."""

    def __init__(
        self,
        *,
        jobs_repo: JobsRepositoryPort,
        pre_ranker: Any,
        profile_service: Any,
        digest_repo: DigestRepositoryPort,
        top_n: int,
        min_score: float,
        initial_lookback_days: int,
        retention_days: int,
        language: str,
        max_job_age_days: int = 0,
    ) -> None:
        self._jobs_repo = jobs_repo
        self._pre_ranker = pre_ranker
        self._profile = profile_service
        self._digest_repo = digest_repo
        self._top_n = top_n
        self._min_score = min_score
        self._initial_lookback_days = initial_lookback_days
        self._retention_days = retention_days
        self._language = language
        self._max_job_age_days = max_job_age_days

    async def run(self) -> Digest:
        now = datetime.now(timezone.utc)
        latest = self._digest_repo.latest()
        cutoff = (
            latest.created_at
            if latest is not None and latest.created_at is not None
            else now - timedelta(days=self._initial_lookback_days)
        )

        view = self._profile.get_for_language(self._language)
        if view is None:
            return self._persist([], cutoff, now)

        new_jobs = self._jobs_repo.list_since(cutoff, status="open")
        # "New" means newly fetched, which includes postings that are months old.
        if (oldest_posted := oldest_posted_cutoff(self._max_job_age_days)) is not None:
            age_limit = JobListCriteria(include_low_quality=True, oldest_posted=oldest_posted)
            new_jobs = [job for job in new_jobs if age_limit.matches(job)]
        candidate_skills = list(view.skills or [])
        # Declared facts lead, as in the job list, so both infer the same level.
        candidate_summary = "\n".join(
            part for part in (getattr(view, "career_facts", ""), view.summary) if part
        )
        # Precompute skill overlap exactly as the jobs-list endpoint does, so the
        # digest's match_score is the SAME combined skill+semantic score the UI
        # shows (and the floor is applied to the same scale). See spec Goal 3.
        skill_set = build_skill_set(candidate_skills)
        skill_by_id = (
            {j.id: score_job_against_skills(j, skill_set) for j in new_jobs}
            if candidate_skills
            else {}
        )
        # rerank recomputes match_score from skill_by_id + ANN semantic for jobs
        # in the vector store; on the passthrough path (no store / not indexed)
        # it keeps each job's persisted match_score — already the jobs-list
        # combined value, so the floor still applies to the same 0-1 scale.
        try:
            ranked = await self._pre_ranker.rerank(
                new_jobs, skill_by_id, candidate_skills, candidate_summary, "boards"
            )
        except Exception:
            logger.exception("autohunt: rerank failed — persisting empty digest")
            get_domain_metrics().automation_failures_total.add(1, {"component": "autohunt_rerank"})
            return self._persist([], cutoff, now)

        qualified = [
            j
            for j in ranked
            if getattr(j, "match_score", None) is not None and j.match_score >= self._min_score
        ][: self._top_n]
        entries = [
            DigestEntry(
                job_id=j.id,
                title=j.title,
                company=j.company,
                url=getattr(j, "url", None),
                score=j.match_score,
            )
            for j in qualified
        ]
        return self._persist(entries, cutoff, now)

    def latest(self) -> Digest | None:
        return self._digest_repo.latest()

    def list_recent(self, limit: int, sort: str | None = None, offset: int = 0) -> list[Digest]:
        return self._digest_repo.list_recent(limit, sort, offset)

    def count(self) -> int:
        return self._digest_repo.count()

    def _persist(self, entries: list[DigestEntry], cutoff: datetime, now: datetime) -> Digest:
        digest = self._digest_repo.add(
            Digest(cutoff_at=cutoff, entries=entries, job_count=len(entries))
        )
        try:
            self._digest_repo.prune_older_than(now - timedelta(days=self._retention_days))
        except Exception:
            logger.exception("autohunt: digest prune failed (non-fatal)")
            get_domain_metrics().automation_failures_total.add(1, {"component": "autohunt_prune"})
        return digest
