from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.agenda.api import router
from hiresense.agenda.api.provider import AgendaProvider
from hiresense.agenda.domain import AgendaPolicy, AgendaService, InterviewScheduleService
from hiresense.agenda.infrastructure import AgendaSnoozeRepository, InterviewRoundRepository
from hiresense.identity.api.dependencies import require_auth
from hiresense.outreach.infrastructure import OutreachRepository
from hiresense.shared.adapters.event_bus import InMemoryEventBus
from hiresense.shared.infrastructure.database import Base
from hiresense.shared.kernel import register_domain_exception_handlers
from hiresense.tracking.domain import TrackingService
from hiresense.tracking.domain.models import ApplicationStatus
from hiresense.tracking.infrastructure import TrackingRepository


@pytest.fixture
def tracking_and_app():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    tracking_repo = TrackingRepository(session_factory=factory)
    tracking = TrackingService(tracking_repo, job_query=None, event_bus=InMemoryEventBus())
    rounds = InterviewRoundRepository(session_factory=factory)
    app = FastAPI()
    register_domain_exception_handlers(app)
    app.state.agenda = AgendaProvider(
        agenda_service=AgendaService(
            tracking_service=tracking,
            status_history=tracking_repo,
            outreach_repo=OutreachRepository(session_factory=factory),
            rounds=rounds,
            snoozes=AgendaSnoozeRepository(session_factory=factory),
            policy=AgendaPolicy(7, 30, 0, 14, 45, 5),
            jobs_by_id=lambda ids: {},
            count_pending_signals=lambda: 0,
            has_profile=lambda: False,
            has_jobs=lambda: False,
        ),
        schedule_service=InterviewScheduleService(rounds=rounds, tracking_service=tracking),
    )
    app.dependency_overrides[require_auth] = lambda: "user"
    app.include_router(router)
    yield tracking, app
    engine.dispose()


def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _body(application_id, **fields) -> dict:
    start = datetime.now(timezone(timedelta(hours=-5))) + timedelta(hours=20)
    return {"application_id": str(application_id), "scheduled_at": start.isoformat(), **fields}


@pytest.mark.asyncio
async def test_interview_lifecycle(tracking_and_app):
    tracking, app = tracking_and_app
    tracked = tracking.track_job("Engineer", "Acme")
    async with _client(app) as client:
        body = _body(tracked.id, kind="technical", interviewer="Sam")
        created = await client.post("/agenda/interviews", json=body)
        assert created.status_code == 201
        saved = created.json()
        # Same instant after a round trip through a store that drops offsets.
        assert datetime.fromisoformat(saved["scheduled_at"]) == datetime.fromisoformat(
            body["scheduled_at"]
        )
        assert tracking.get(tracked.id).status == "interviewing"

        items = (await client.get("/agenda")).json()["items"]
        assert [i["kind"] for i in items] == ["interview_upcoming"]

        calendar = await client.get("/agenda/interviews/calendar.ics")
        assert calendar.headers["content-type"].startswith("text/calendar")
        assert "Technical interview: Acme (Engineer)" in calendar.text
        single = await client.get(f"/agenda/interviews/{saved['id']}/calendar.ics")
        assert single.text.count("BEGIN:VEVENT") == 1

        url = f"/agenda/interviews/{saved['id']}"
        patched = await client.patch(url, json={"outcome": "passed", "interviewer": None})
        assert (patched.json()["outcome"], patched.json()["interviewer"]) == ("passed", None)
        assert patched.json()["kind"] == "technical"
        assert (await client.get("/agenda")).json()["items"] == []
        assert "VEVENT" not in (await client.get("/agenda/interviews/calendar.ics")).text

        assert (await client.delete(url)).status_code == 204
        listed = await client.get("/agenda/interviews", params={"application_id": str(tracked.id)})
        assert listed.json() == []
        assert (await client.delete(url)).status_code == 404
        assert (await client.patch(url, json={"notes": "x"})).status_code == 404


@pytest.mark.asyncio
async def test_scheduling_guards(tracking_and_app):
    tracking, app = tracking_and_app
    closed = tracking.track_job("Engineer", "Acme")
    await tracking.update_status(closed.id, ApplicationStatus.REJECTED)
    async with _client(app) as client:
        assert (await client.post("/agenda/interviews", json=_body(closed.id))).status_code == 409
        assert (
            await client.post("/agenda/interviews", json=_body(uuid.uuid4()))
        ).status_code == 404
        naive = {"application_id": str(closed.id), "scheduled_at": "2027-01-04T10:00:00"}
        assert (await client.post("/agenda/interviews", json=naive)).status_code == 422


@pytest.mark.asyncio
async def test_snooze_can_be_repeated(tracking_and_app):
    tracking, app = tracking_and_app
    tracked = tracking.track_job("Engineer", "Acme")
    snooze = {"application_id": str(tracked.id), "kind": "apply", "days": 2}
    async with _client(app) as client:
        assert [i["kind"] for i in (await client.get("/agenda")).json()["items"]] == ["apply"]
        assert (await client.post("/agenda/snooze", json=snooze)).status_code == 204
        assert (await client.post("/agenda/snooze", json={**snooze, "days": 5})).status_code == 204
        assert (await client.get("/agenda")).json()["items"] == []
        missing = {**snooze, "application_id": str(uuid.uuid4())}
        assert (await client.post("/agenda/snooze", json=missing)).status_code == 404
