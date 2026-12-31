"""An application recorded through the API is flagged in the jobs list.

Both routes run on the real tracking service, provider and repository, so a
broken lookup between the two modules fails here instead of hiding the badge.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.identity.api.dependencies import require_auth
from hiresense.ingestion.api import get_job_query, get_portal_scanner
from hiresense.ingestion.api import router as ingestion_router
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.profile.api.dependencies import get_profile_service
from hiresense.shared.adapters.event_bus import InMemoryEventBus
from hiresense.shared.infrastructure.database import Base
from hiresense.tracking.api import router as tracking_router
from hiresense.tracking.api.provider import TrackingProvider
from hiresense.tracking.domain import TrackingService
from hiresense.tracking.infrastructure import TrackingRepository

_JOB = NormalizedJob(
    id="job-1",
    title="Agentic AI Engineer",
    company="Acme Inc.",
    description="Build agents",
    skills=["python"],
    location="Latin America",
    source="acme",
    source_type="api",
    language="en",
    url="https://example.com/job-1",
)


class _Jobs:
    def __init__(self, jobs: list[NormalizedJob]) -> None:
        self._jobs = jobs

    def list_jobs(self, criteria=None) -> list[NormalizedJob]:
        return self._jobs

    def get_job_by_id(self, job_id: str) -> None:
        return None

    def persist_scores_batch(self, updates) -> None:
        pass


class _NoProfiles:
    async def list_profiles(self) -> list:
        return []


@pytest.fixture
def repo_and_app() -> Iterator[tuple[TrackingRepository, FastAPI]]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    repo = TrackingRepository(session_factory=sessionmaker(bind=engine, expire_on_commit=False))
    app = FastAPI()
    app.state.tracking = TrackingProvider(
        TrackingService(repo, job_query=None, event_bus=InMemoryEventBus())
    )
    app.dependency_overrides[get_job_query] = lambda: _Jobs([_JOB])
    app.dependency_overrides[get_portal_scanner] = lambda: _Jobs([])
    app.dependency_overrides[get_profile_service] = lambda: _NoProfiles()
    app.dependency_overrides[require_auth] = lambda: "user"
    app.include_router(ingestion_router)
    app.include_router(tracking_router)
    yield repo, app
    engine.dispose()


@pytest.mark.asyncio
async def test_a_past_application_is_dated_and_flagged(repo_and_app) -> None:
    repo, app = repo_and_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        before = await client.get("/ingestion/jobs?tab=boards")
        created = await client.post(
            "/tracking",
            json={
                "title": "Python Backend Engineer",
                "company": "ACME",
                "applied_at": "2026-08-23T12:00:00Z",
            },
        )
        after = await client.get("/ingestion/jobs?tab=boards")

    assert before.json()["prior_applications_by_job"] == {}
    assert created.status_code == 201
    prior = after.json()["prior_applications_by_job"]["job-1"]
    assert (prior["title"], prior["status"]) == ("Python Backend Engineer", "applied")
    assert prior["applied_at"].startswith("2026-08-23")
    # Follow-up reminders and the funnel read this date.
    [entry] = repo.list_history()
    assert entry.changed_at.date().isoformat() == "2026-08-23"
