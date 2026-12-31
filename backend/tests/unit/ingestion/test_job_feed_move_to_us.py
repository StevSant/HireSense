import pytest

from hiresense.ingestion.api.job_feed_service import JobFeedService
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import InternationalPathway


def _job(job_id: str, **overrides: object) -> NormalizedJob:
    values: dict[str, object] = {
        "id": job_id,
        "source_id": job_id,
        "title": f"Software Engineer {job_id}",
        "company": f"Company {job_id}",
        "description": f"Build {job_id}.",
        "source": "linkedin",
        "source_type": "api",
        "url": f"https://example.com/{job_id}",
        "location": "Austin, TX",
        "countries": ["United States"],
        "remote_modality": "on_site",
    }
    return NormalizedJob(**values | overrides)


class _Jobs:
    def __init__(self, jobs: list[NormalizedJob]) -> None:
        self._jobs = jobs

    def list_jobs(self, criteria: object = None) -> list[NormalizedJob]:  # noqa: ARG002
        return self._jobs


class _NoProfiles:
    async def list_profiles(self) -> list[object]:
        return []


class _Index:
    def approvals_for(self, company: str) -> int | None:
        return 8 if company == "Company past" else None


@pytest.mark.asyncio
async def test_move_to_us_ranks_by_chance_and_ignores_the_home_country_filter() -> None:
    jobs = [_job("past"), _job("plain"), _job("sponsor", visa_sponsorship_available=True)]
    feed = JobFeedService(
        job_query=_Jobs(jobs),
        scanner=_Jobs([]),
        profile_service=_NoProfiles(),
        portfolio_enrichment=None,
        semantic_scoring=None,
        quick_scoring=None,
        pre_ranker=None,
        network_repo=None,
        deep_analysis=None,
        settings=None,
        h1b_index=_Index(),
    )

    page = await feed.list_jobs(
        tab="boards",
        user_location="Ecuador",
        strict_location=True,
        international_pathway=InternationalPathway.US_MOVE,
    )

    assert [job.id for job in page.jobs] == ["sponsor", "past"]
    assert page.jobs[1].relocation_reasons == ["8 new H-1B approvals on record"]
