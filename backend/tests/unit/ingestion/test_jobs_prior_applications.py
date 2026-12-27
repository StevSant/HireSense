"""The jobs list says when the candidate already applied to a job's company."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from hiresense.identity.api.dependencies import require_auth
from hiresense.ingestion.api import get_job_query, get_portal_scanner, router
from hiresense.ingestion.api.dependencies import (
    get_application_history,
    get_semantic_scoring,
)
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.profile.api.dependencies import get_profile_service
from hiresense.tracking.domain.models import TrackedApplication


def _job(id: str, company: str) -> NormalizedJob:
    return NormalizedJob(
        id=id,
        title="Backend Engineer",
        company=company,
        description="Backend role",
        skills=["python"],
        location="Remote",
        source="remotive",
        source_type="api",
        language="en",
        url=f"https://example.com/{id}",
    )


class FakeJobs:
    def __init__(self, jobs: list[NormalizedJob]) -> None:
        self._jobs = jobs

    def list_jobs(self, criteria=None) -> list[NormalizedJob]:
        return self._jobs

    def persist_scores_batch(self, updates) -> None:
        pass


class FakeProfileService:
    async def list_profiles(self):
        return []


class FakeHistory:
    def __init__(self, applications: list[TrackedApplication]) -> None:
        self._applications = applications

    def list(self) -> list[TrackedApplication]:
        return self._applications


async def _prior(jobs: list[NormalizedJob], history: FakeHistory | None) -> dict:
    app = FastAPI()
    app.dependency_overrides[get_job_query] = lambda: FakeJobs(jobs)
    app.dependency_overrides[get_portal_scanner] = lambda: FakeJobs([])
    app.dependency_overrides[get_profile_service] = lambda: FakeProfileService()
    app.dependency_overrides[get_semantic_scoring] = lambda: None
    app.dependency_overrides[require_auth] = lambda: "test-user"
    if history is not None:
        app.dependency_overrides[get_application_history] = lambda: history
    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/ingestion/jobs?tab=boards")
    assert response.status_code == 200
    return response.json()["prior_applications_by_job"]


@pytest.mark.asyncio
async def test_flags_only_jobs_at_companies_already_applied_to() -> None:
    history = FakeHistory(
        [
            TrackedApplication(
                title="Python Developer",
                company="ACME",
                status="rejected",
                applied_at=datetime(2026, 8, 23, tzinfo=timezone.utc),
            )
        ]
    )

    prior = await _prior([_job("a", "Acme Inc."), _job("b", "Other Corp")], history)

    assert set(prior) == {"a"}
    assert prior["a"]["title"] == "Python Developer"
    assert prior["a"]["status"] == "rejected"
    assert prior["a"]["applied_at"].startswith("2026-08-23")


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["saved", "rejected"])
async def test_a_job_saved_or_dropped_without_applying_is_not_an_application(status: str) -> None:
    history = FakeHistory([TrackedApplication(title="Dev", company="Acme", status=status)])

    assert await _prior([_job("a", "Acme")], history) == {}


@pytest.mark.asyncio
async def test_the_most_recent_application_wins_even_with_naive_dates() -> None:
    history = FakeHistory(
        [
            TrackedApplication(
                title="New",
                company="Acme",
                status="applied",
                applied_at=datetime(2026, 11, 1, tzinfo=timezone.utc).replace(tzinfo=None),
            ),
            TrackedApplication(title="Undated", company="Acme", status="applied"),
            TrackedApplication(
                title="Old",
                company="Acme",
                status="rejected",
                applied_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
            ),
        ]
    )

    prior = await _prior([_job("a", "Acme")], history)

    assert prior["a"]["title"] == "New"


@pytest.mark.asyncio
async def test_a_blank_company_never_matches_another_blank_company() -> None:
    history = FakeHistory([TrackedApplication(title="Dev", company="", status="applied")])

    assert await _prior([_job("a", "")], history) == {}


@pytest.mark.asyncio
async def test_the_list_works_without_the_tracking_module() -> None:
    assert await _prior([_job("a", "Acme")], None) == {}
