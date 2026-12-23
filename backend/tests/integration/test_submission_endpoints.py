import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.identity.api.dependencies import require_admin, require_auth
from hiresense.shared.infrastructure import registry  # noqa: F401
from hiresense.shared.infrastructure.database import Base
from hiresense.submission.api import LEASE_TOKEN_HEADER
from hiresense.submission.api import router as submission_router
from hiresense.submission.api.dependencies import get_submission_provider
from hiresense.submission.api.provider import SubmissionProvider
from hiresense.submission.domain import (
    MALFORMED_AGENT_ACTION_REASON,
    AgentContext,
    EscalateAction,
    SubmissionService,
    SubmissionStatus,
    SubmitAction,
)
from hiresense.submission.infrastructure import SubmissionRepositoryImpl


class _Agent:
    def __init__(self, action=None):
        self.action = action or SubmitAction(selector="#go", dry_run=True)

    async def next_action(self, *, observation, context):
        if isinstance(self.action, Exception):
            raise self.action
        return self.action


class _Bank:
    def __init__(self):
        self.remembered = []

    async def remember(self, answers):
        self.remembered.extend(answers)


class _ContextBuilder:
    async def build(self, attempt):
        return AgentContext()


@pytest.fixture()
def harness():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    repo = SubmissionRepositoryImpl(session_factory=sessionmaker(bind=engine))
    bank = _Bank()

    def build(action=None, daily_cap=10):
        service = SubmissionService(
            repo,
            _Agent(action),
            bank,
            daily_cap=daily_cap,
            lease_seconds=300,
            max_attempts=2,
        )
        app = FastAPI()
        provider = SubmissionProvider(service=service, repo=repo, context_builder=_ContextBuilder())
        app.dependency_overrides[get_submission_provider] = lambda: provider
        app.dependency_overrides[require_auth] = lambda: {"sub": "u"}
        app.dependency_overrides[require_admin] = lambda: {"sub": "admin"}
        app.include_router(submission_router)
        return app, service

    return build, repo, bank


def _client(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


def _enqueue_body(**kw):
    body = {
        "application_id": str(uuid.uuid4()),
        "job_id": "job-1",
        "packet_id": str(uuid.uuid4()),
        "channel": "ats_form",
        "target_url": "https://boards.greenhouse.io/acme/jobs/1",
    }
    body.update(kw)
    return body


async def _fence(client):
    """Lease the one queued attempt; the headers proving that lease (#277)."""
    leased = await client.post("/submission/lease", json={"runner_id": "r1", "capacity": 5})
    [attempt] = leased.json()
    return {LEASE_TOKEN_HEADER: attempt["lease_token"]}


async def test_enqueue_then_lease_then_observe(harness):
    build, repo, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        assert created.status_code == 201

        leased = await client.post("/submission/lease", json={"runner_id": "r1", "capacity": 5})
        assert leased.status_code == 200
        fence = {LEASE_TOKEN_HEADER: leased.json()[0]["lease_token"]}
        assert len(leased.json()) == 1
        attempt_id = leased.json()[0]["id"]
        assert leased.json()[0]["status"] == SubmissionStatus.CLAIMED.value

        observed = await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={
                "observation": {
                    "url": "https://boards.greenhouse.io/acme/jobs/1",
                    "title": "Apply",
                    "fields": [],
                }
            },
        )
        assert observed.status_code == 200
        assert observed.json()["kind"] == "submit"
        assert observed.json()["dry_run"] is True


async def test_enqueue_beyond_the_daily_cap_returns_409(harness):
    build, _, _ = harness
    app, _ = build(daily_cap=1)
    async with _client(app) as client:
        assert (await client.post("/submission/enqueue", json=_enqueue_body())).status_code == 201
        second = await client.post("/submission/enqueue", json=_enqueue_body())
    assert second.status_code == 409
    assert "cap" in second.json()["detail"].lower()


async def test_duplicate_live_attempt_returns_409(harness):
    build, _, _ = harness
    app, _ = build()
    app_id = str(uuid.uuid4())
    async with _client(app) as client:
        await client.post("/submission/enqueue", json=_enqueue_body(application_id=app_id))
        second = await client.post("/submission/enqueue", json=_enqueue_body(application_id=app_id))
    assert second.status_code == 409


async def test_escalated_attempts_are_listable_and_resumable(harness):
    build, repo, bank = harness
    app, _ = build(action=EscalateAction(reason="Desired salary", fields=["#salary"]))
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )

        listed = await client.get("/submission/attempts", params={"status": "escalated"})
        assert [a["id"] for a in listed.json()] == [attempt_id]
        assert listed.json()[0]["escalated_fields"] == ["#salary"]

        resumed = await client.post(
            f"/submission/attempts/{attempt_id}/resume",
            json={"answers": {"Desired salary": "70000 EUR"}},
        )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == SubmissionStatus.QUEUED.value
    assert bank.remembered == [("Desired salary", "70000 EUR")]


async def test_resume_after_a_live_submit_click_needs_confirmation(harness):
    build, _, bank = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(
            f"/submission/attempts/{attempt_id}/complete",
            headers=fence,
            json={
                "status": "escalated",
                "evidence": {"reason": "unconfirmed", "fields": ["#go"], "submit_clicked": True},
            },
        )
        refused = await client.post(
            f"/submission/attempts/{attempt_id}/resume", json={"answers": {"#go": "x"}}
        )
        confirmed = await client.post(
            f"/submission/attempts/{attempt_id}/resume",
            json={"answers": {"#go": "x"}, "confirm_resubmit": True},
        )
    assert refused.status_code == 409
    assert "already clicked" in refused.json()["detail"]
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == SubmissionStatus.QUEUED.value
    # A runner escalation asks no question, so nothing reaches the answer bank.
    assert bank.remembered == []


async def test_audit_tape_is_readable(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )
        events = await client.get(f"/submission/attempts/{attempt_id}/events")
    assert events.status_code == 200
    assert [e["kind"] for e in events.json()] == ["submit"]


async def test_complete_records_evidence(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        done = await client.post(
            f"/submission/attempts/{attempt_id}/complete",
            headers=fence,
            json={
                "status": "submitted",
                "evidence": {"final_url": "https://x.test/thanks"},
            },
        )
    assert done.status_code == 200
    assert done.json()["evidence"]["final_url"] == "https://x.test/thanks"


async def test_abandon_marks_terminal(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        done = await client.post(f"/submission/attempts/{attempt_id}/abandon")
    assert done.json()["status"] == SubmissionStatus.ABANDONED.value


async def test_unknown_attempt_returns_404(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        resp = await client.post(
            f"/submission/attempts/{uuid.uuid4()}/resume", json={"answers": {}}
        )
    assert resp.status_code == 404


async def test_heartbeat_extends_the_lease(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        leased = await client.post("/submission/lease", json={"runner_id": "r1", "capacity": 5})
        before = leased.json()[0]["lease_expires_at"]
        fence = {LEASE_TOKEN_HEADER: leased.json()[0]["lease_token"]}
        beat = await client.post(f"/submission/attempts/{attempt_id}/heartbeat", headers=fence)
    assert beat.status_code == 200
    assert beat.json()["lease_expires_at"] >= before


async def test_submit_intent_needs_a_live_lease(harness):
    """#269: 409 tells the runner not to click; 200 means the checkpoint landed."""
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        url = f"/submission/attempts/{attempt_id}/submit-intent"
        refused = await client.post(url, json={"selector": "#go"})
        fence = await _fence(client)
        accepted = await client.post(url, json={"selector": "#go"}, headers=fence)
        missing = await client.post(
            f"/submission/attempts/{uuid.uuid4()}/submit-intent", json={"selector": "#go"}
        )
    assert refused.status_code == 409
    assert accepted.status_code == 200
    assert accepted.json()["evidence"]["submit_intent_at"]
    assert missing.status_code == 404


async def test_heartbeat_is_refused_once_no_runner_holds_the_attempt(harness):
    """#275: a heartbeat must not keep a lease alive on an attempt that a human
    took over (here: escalated by the agent, then abandoned)."""
    build, repo, _ = harness
    app, _ = build(action=EscalateAction(reason="Desired salary", fields=["#salary"]))
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        queued_beat = await client.post(f"/submission/attempts/{attempt_id}/heartbeat")
        fence = await _fence(client)
        await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )
        before = repo.get(uuid.UUID(attempt_id))
        escalated_beat = await client.post(
            f"/submission/attempts/{attempt_id}/heartbeat", headers=fence
        )
    assert queued_beat.status_code == 409
    assert escalated_beat.status_code == 409
    assert repo.get(uuid.UUID(attempt_id)) == before


async def test_resume_is_refused_unless_the_attempt_is_escalated(harness):
    build, _, bank = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        await _fence(client)
        refused = await client.post(
            f"/submission/attempts/{attempt_id}/resume",
            json={"answers": {"Q": "A"}, "confirm_resubmit": True},
        )
        current = await client.get(f"/submission/attempts/{attempt_id}")
    assert refused.status_code == 409
    assert "not waiting for review" in refused.json()["detail"]
    assert current.json()["status"] == SubmissionStatus.CLAIMED.value
    assert bank.remembered == []


async def test_observe_is_refused_once_a_human_abandoned_the_attempt(harness):
    """#275 follow-up: a runner still mid-run must not escalate (or act on) an
    attempt the candidate abandoned."""
    build, repo, _ = harness
    app, _ = build(action=EscalateAction(reason="Desired salary", fields=["#salary"]))
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(f"/submission/attempts/{attempt_id}/abandon")
        refused = await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )
        tape = await client.get(f"/submission/attempts/{attempt_id}/events")
    assert refused.status_code == 409
    stored = repo.get(uuid.UUID(attempt_id))
    assert stored.status is SubmissionStatus.ABANDONED
    assert stored.escalation_reason is None
    assert tape.json() == []


# --- #277: observe's 404 means "no such attempt", nothing else ---------------


def _validation_error():
    try:
        SubmitAction.model_validate({})
    except ValueError as exc:  # pydantic.ValidationError is a ValueError
        return exc
    raise AssertionError("expected a validation error")


async def test_a_malformed_agent_action_escalates_instead_of_answering_404(harness):
    build, repo, _ = harness
    app, _ = build(action=_validation_error())
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        observed = await client.post(
            f"/submission/attempts/{attempt_id}/observe",
            headers=fence,
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )
        tape = await client.get(f"/submission/attempts/{attempt_id}/events")
    assert observed.status_code == 200
    assert observed.json()["kind"] == "escalate"
    stored = repo.get(uuid.UUID(attempt_id))
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.escalation_reason == MALFORMED_AGENT_ACTION_REASON
    assert [e["kind"] for e in tape.json()] == ["escalate"]


async def test_observe_on_a_missing_attempt_is_still_404(harness):
    build, _, _ = harness
    app, _ = build()
    async with _client(app) as client:
        resp = await client.post(
            f"/submission/attempts/{uuid.uuid4()}/observe",
            json={"observation": {"url": "https://x.test", "title": "t", "fields": []}},
        )
    assert resp.status_code == 404


async def test_resume_that_keeps_racing_a_change_is_a_409_asking_to_retry(harness):
    build, repo, _ = harness
    app, service = build()

    class _Racing:
        """Rewrites the evidence before every compare-and-set."""

        def __init__(self, inner):
            self._inner = inner
            self._n = 0

        def __getattr__(self, name):
            return getattr(self._inner, name)

        def update_if_status(self, attempt, **kw):
            self._n += 1
            current = self._inner.get(attempt.id)
            self._inner.update(current.model_copy(update={"evidence": {"n": self._n}}))
            return self._inner.update_if_status(attempt, **kw)

    service._repo = _Racing(repo)
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = uuid.UUID(created.json()["id"])
        repo.update(repo.get(attempt_id).model_copy(update={"status": SubmissionStatus.ESCALATED}))
        resp = await client.post(f"/submission/attempts/{attempt_id}/resume", json={"answers": {}})
    assert resp.status_code == 409
    assert "changed while you were resuming" in resp.json()["detail"]
    assert repo.get(attempt_id).status is SubmissionStatus.ESCALATED


async def test_abandon_after_the_runner_submitted_is_a_409(harness):
    build, repo, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(
            f"/submission/attempts/{attempt_id}/complete",
            headers=fence,
            json={"status": "submitted", "evidence": {}},
        )
        refused = await client.post(f"/submission/attempts/{attempt_id}/abandon")
    assert refused.status_code == 409
    assert "already submitted" in refused.json()["detail"]
    assert repo.get(uuid.UUID(attempt_id)).status is SubmissionStatus.SUBMITTED


async def test_a_runner_report_after_an_abandon_is_a_409(harness):
    build, repo, _ = harness
    app, _ = build()
    async with _client(app) as client:
        created = await client.post("/submission/enqueue", json=_enqueue_body())
        attempt_id = created.json()["id"]
        fence = await _fence(client)
        await client.post(f"/submission/attempts/{attempt_id}/abandon")
        refused = await client.post(
            f"/submission/attempts/{attempt_id}/complete",
            headers=fence,
            json={"status": "submitted", "evidence": {}},
        )
    assert refused.status_code == 409
    assert repo.get(uuid.UUID(attempt_id)).status is SubmissionStatus.ABANDONED
