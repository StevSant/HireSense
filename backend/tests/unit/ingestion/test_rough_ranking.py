"""How the cheap ranking treats level, missing similarity and the score floor."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from hiresense.ingestion.api.job_feed_service import JobFeedService
from hiresense.ingestion.domain.job_filter import JobQueryParams, meets_min_score
from hiresense.ingestion.domain.job_query_service import JobQueryService
from hiresense.ingestion.domain.job_scorer import apply_level_penalty
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.profile_hash import score_profile_hash
from hiresense.ingestion.domain.semantic_pre_ranker import SemanticPreRanker
from hiresense.ingestion.domain.seniority import SeniorityLevel
from hiresense.ingestion.infrastructure import InMemoryJobsRepository
from hiresense.shared.ports.vector_store import ScoredResult


def _job(job_id: str, title: str = "Software Engineer", **extra: object) -> NormalizedJob:
    return NormalizedJob(
        id=job_id,
        title=title,
        company="Acme",
        description="Python",
        source="x",
        source_type="api",
        url=f"https://example.com/{job_id}",
        **extra,
    )


class _Jobs:
    def __init__(self, jobs: list[NormalizedJob]) -> None:
        self._jobs = jobs

    def list_jobs(self, criteria: object = None) -> list[NormalizedJob]:  # noqa: ARG002
        return self._jobs

    def persist_scores_batch(self, updates: object) -> None:
        pass


class _Profiles:
    async def list_profiles(self) -> list[object]:
        return [SimpleNamespace(skills=["Python"], sections=[], apply_profile=None)]


class _Quick:
    def __init__(self, can_score: bool) -> None:
        self.can_score = can_score

    async def score_page(self, *args: object, **kwargs: object) -> dict[str, object]:  # noqa: ARG002
        return {}


class _Store:
    def __init__(self, scores: dict[str, float]) -> None:
        self._scores = scores

    async def search(self, query: object, *, top_k: int, filters: object) -> list[ScoredResult]:  # noqa: ARG002
        return [ScoredResult(id=i, score=s, metadata={}) for i, s in self._scores.items()]


class _Embedding:
    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0] for _ in texts]


def _ranker(scores: dict[str, float]) -> SemanticPreRanker:
    return SemanticPreRanker(
        _Store(scores),
        _Embedding(),
        top_k_cap=10,
        skill_weight=0.4,
        semantic_weight=0.6,
        level_penalty=0.15,
    )


def test_penalty_grows_with_the_level_gap() -> None:
    def penalized(title: str) -> float | None:
        return apply_level_penalty(1.0, _job("a", title), SeniorityLevel.JUNIOR, 0.15)

    assert penalized("Junior Engineer") == 1.0
    assert penalized("Senior Engineer") == pytest.approx(0.7)
    assert penalized("Staff Engineer") == pytest.approx(0.55)


def test_no_penalty_when_the_candidate_level_is_unknown() -> None:
    job = _job("a", "Staff Engineer")

    assert apply_level_penalty(0.8, job, SeniorityLevel.UNKNOWN, 0.15) == 0.8


@pytest.mark.asyncio
async def test_a_reachable_role_outranks_a_closer_senior_one() -> None:
    jobs = [_job("staff", "Staff Engineer"), _job("open")]

    ranked = await _ranker({"staff": 0.6, "open": 0.5}).rerank(
        jobs, {"staff": 0.5, "open": 0.5}, ["Python"], "Career level: junior", "boards"
    )

    assert [job.id for job in ranked] == ["open", "staff"]


@pytest.mark.asyncio
async def test_a_job_without_similarity_does_not_win_on_keywords_alone() -> None:
    jobs = [_job("unindexed"), _job("indexed")]

    ranked = await _ranker({"indexed": 0.5}).rerank(
        jobs, {"unindexed": 0.7, "indexed": 0.7}, ["Python"], "Backend", "boards"
    )
    by_id = {job.id: job for job in ranked}

    assert by_id["unindexed"].match_score == pytest.approx(by_id["indexed"].match_score)
    assert by_id["unindexed"].semantic_score is None


@pytest.mark.asyncio
async def test_a_similarity_computed_elsewhere_is_kept() -> None:
    jobs = [_job("direct", semantic_score=0.8), _job("indexed")]

    ranked = await _ranker({"indexed": 0.5}).rerank(
        jobs, {"direct": 0.5, "indexed": 0.5}, ["Python"], "Backend", "boards"
    )

    assert {job.id: job.match_score for job in ranked}["direct"] == pytest.approx(0.68)


@pytest.mark.asyncio
@pytest.mark.parametrize(("can_score", "listed"), [(True, ["vague", "near"]), (False, ["vague"])])
async def test_default_floor_is_only_lowered_when_the_llm_can_score(
    can_score: bool, listed: list[str]
) -> None:
    near = _job("near", semantic_score=0.3)
    vague = _job("vague", title="Backend Developer").model_copy(update={"description": "Join us"})
    feed = JobFeedService(
        job_query=_Jobs([near, vague]),
        scanner=_Jobs([]),
        profile_service=_Profiles(),
        portfolio_enrichment=None,
        semantic_scoring=None,
        quick_scoring=_Quick(can_score),
        pre_ranker=None,
        network_repo=None,
        deep_analysis=None,
        settings=SimpleNamespace(
            ingestion_min_match_score=0.4,
            ingestion_rough_score_margin=0.15,
            ingestion_max_job_age_days=0,
            ingestion_max_portal_job_age_days=0,
            ingestion_max_page_size=100,
            ingestion_source_champions_per_source=0,
            ingestion_match_scoring_window=0,
            prerank_weight_skill=0.4,
            prerank_weight_semantic=0.6,
            prerank_level_penalty=0.15,
        ),
    )

    page = await feed.list_jobs(tab="boards")

    assert sorted(job.id for job in page.jobs) == sorted(listed)


def test_rough_scores_use_their_own_floor() -> None:
    params = JobQueryParams(min_score=0.4, rough_min_score=0.25)

    assert meets_min_score(_job("a", match_score=0.3), params)
    assert not meets_min_score(_job("a", match_score=0.2), params)
    assert not meets_min_score(_job("a", match_score=0.3, llm_score=0.3), params)
    assert not meets_min_score(_job("a", match_score=0.3), JobQueryParams(min_score=0.4))


def test_an_edit_late_in_the_cv_changes_the_profile_hash() -> None:
    cv = "x" * 6000

    assert score_profile_hash(["Python"], cv) != score_profile_hash(["Python"], cv + " new job")


@pytest.mark.asyncio
async def test_boards_and_portals_have_their_own_age_limits() -> None:
    posted = datetime.now(timezone.utc) - timedelta(days=120)
    boards, portals = InMemoryJobsRepository(), InMemoryJobsRepository()
    boards.upsert(_job("board").model_copy(update={"posted_date": posted}))
    portals.upsert(_job("portal").model_copy(update={"posted_date": posted}))
    feed = JobFeedService(
        job_query=JobQueryService(boards),
        scanner=JobQueryService(portals),
        profile_service=_Profiles(),
        portfolio_enrichment=None,
        semantic_scoring=None,
        quick_scoring=None,
        pre_ranker=None,
        network_repo=None,
        deep_analysis=None,
        settings=SimpleNamespace(
            ingestion_min_match_score=0.0,
            ingestion_rough_score_margin=0.0,
            ingestion_max_job_age_days=90,
            ingestion_max_portal_job_age_days=180,
            ingestion_max_page_size=100,
            ingestion_source_champions_per_source=0,
            ingestion_match_scoring_window=0,
            prerank_weight_skill=0.4,
            prerank_weight_semantic=0.6,
            prerank_level_penalty=0.15,
        ),
    )

    assert (await feed.list_jobs(tab="boards")).total == 0
    assert (await feed.list_jobs(tab="boards", max_age_days=0)).total == 1
    assert (await feed.list_jobs(tab="portals")).total == 1
