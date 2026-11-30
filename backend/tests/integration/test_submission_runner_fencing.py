"""A stalled runner must never act on an attempt that was re-leased (#277).

End to end through the real stack: AgentLoop -> SubmissionClient -> /submission
routes -> SubmissionService -> SQL repository. Only the browser is faked.

Runner A leases an attempt and stalls (a GC pause, a sleeping laptop). Its
lease expires, the sweep re-queues the attempt, and runner B leases it -- with
the SAME runner id, as two overlapping `apply-agent` runs on one machine would.
When A wakes up, every call it makes under its old lease is refused with 409,
it stops, and it never clicks submit.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.identity.api.dependencies import require_admin, require_auth
from hiresense.runner import LEASE_TOKEN_HEADER as RUNNER_LEASE_TOKEN_HEADER
from hiresense.runner import AgentLoop, LeaseLostError, SubmissionClient, serialize_dom
from hiresense.shared.infrastructure import registry  # noqa: F401
from hiresense.shared.infrastructure.database import Base
from hiresense.submission.api import LEASE_TOKEN_HEADER, SubmissionProvider
from hiresense.submission.api import router as submission_router
from hiresense.submission.api.dependencies import get_submission_provider
from hiresense.submission.domain import (
    SUBMIT_INTENT_KEY,
    AgentContext,
    AnswerSource,
    FieldAnswer,
    FillFieldsAction,
    SubmissionService,
    SubmissionStatus,
    SubmitAction,
)
from hiresense.submission.infrastructure import SubmissionRepositoryImpl

_LEASE_SECONDS = 60
_RUNNER_ID = "same-host-hiresense.runner.cli"
_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<label for="email">Email</label><input id="email" type="email" value="a@b.c">'
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)
_THANKS = "<html><body><h1>Thank you for applying</h1></body></html>"


class _Driver:
    """A fake browser that can stall inside one of its calls until released."""

    def __init__(self, *, stall_in: str | None = None) -> None:
        self.stall_in = stall_in
        self.stalled = asyncio.Event()
        self.released = asyncio.Event()
        self.clicks = 0
        self.fills = 0

    async def _maybe_stall(self, name: str) -> None:
        if self.stall_in == name:
            self.stall_in = None
            self.stalled.set()
            await self.released.wait()

    async def goto(self, url):
        pass

    async def html(self):
        return _THANKS if self.clicks else _PAGE

    async def url(self):
        return "https://x.test/thanks" if self.clicks else "https://x.test/apply"

    async def title(self):
        return "Apply"

    async def text(self):
        return "Thank you"

    async def challenge_present(self):
        return False

    async def fill(self, selector, value):
        await self._maybe_stall("fill")
        self.fills += 1

    async def upload(self, selector, path):
        pass

    async def click(self, selector):
        self.clicks += 1

    async def describe_target(self, selector):
        await self._maybe_stall("describe_target")
        fields = serialize_dom(await self.html(), url=await self.url())["fields"]
        matches = [f for f in fields if f["selector"] == selector]
        if len(matches) != 1:
            return {"count": len(matches), "label": None, "field_type": None}
        return {"count": 1, "label": matches[0]["label"], "field_type": matches[0]["field_type"]}

    async def control_detached(self, selector):
        return True


class _Agent:
    """Hands out `script` in order, then submits live."""

    def __init__(self, script=()) -> None:
        self.script = list(script)

    async def next_action(self, *, observation, context):
        if self.script:
            return self.script.pop(0)
        return SubmitAction(selector="#go", dry_run=False)


class _Bank:
    async def remember(self, answers):
        pass


class _ContextBuilder:
    async def build(self, attempt):
        return AgentContext()


class _Clock:
    def __init__(self) -> None:
        self.now = datetime.now(timezone.utc)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture()
def stack():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    repo = SubmissionRepositoryImpl(session_factory=sessionmaker(bind=engine))
    clock = _Clock()
    agent = _Agent()
    service = SubmissionService(
        repo,
        agent,
        _Bank(),
        daily_cap=10,
        lease_seconds=_LEASE_SECONDS,
        max_attempts=5,
        clock=clock,
    )
    app = FastAPI()
    provider = SubmissionProvider(service=service, repo=repo, context_builder=_ContextBuilder())
    app.dependency_overrides[get_submission_provider] = lambda: provider
    app.dependency_overrides[require_auth] = lambda: {"sub": "u"}
    app.dependency_overrides[require_admin] = lambda: {"sub": "admin"}
    app.include_router(submission_router)

    def new_client() -> SubmissionClient:
        client = SubmissionClient("http://t", token="")
        client._http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t"
        )
        return client

    attempt = service.enqueue(
        application_id=uuid.uuid4(),
        job_id="job-1",
        packet_id=uuid.uuid4(),
        channel="ats_form",
        target_url="https://x.test/apply",
    )
    return service, repo, clock, agent, new_client, attempt


async def _expire_and_release_to_b(clock, client_b):
    """A's lease runs out; B's poll sweeps it back to the queue and claims it."""
    clock.now += timedelta(seconds=_LEASE_SECONDS * 10)
    [leased_b] = await client_b.lease(_RUNNER_ID, capacity=1)
    return leased_b


def test_runner_and_api_agree_on_the_header_name():
    assert RUNNER_LEASE_TOKEN_HEADER == LEASE_TOKEN_HEADER


async def test_stalled_runner_never_clicks_after_its_attempt_was_re_leased(stack):
    """Stalls right before the submit click's target check: A wakes up holding
    a submit action, but its submit-intent is refused, so it never clicks."""
    _, repo, clock, _, new_client, attempt = stack
    client_a, client_b = new_client(), new_client()
    driver_a = _Driver(stall_in="describe_target")

    [leased_a] = await client_a.lease(_RUNNER_ID, capacity=1)
    loop_a = AgentLoop(client_a, driver_a, max_steps=3, submit_settle_ms=0)
    run_a = asyncio.create_task(loop_a.run(leased_a))
    await asyncio.wait_for(driver_a.stalled.wait(), timeout=5)

    leased_b = await _expire_and_release_to_b(clock, client_b)
    assert leased_b["id"] == str(attempt.id)
    assert leased_b["lease_token"] != leased_a["lease_token"]

    driver_a.released.set()
    await asyncio.wait_for(run_a, timeout=5)

    # A stopped without clicking and without leaving a checkpoint behind.
    assert driver_a.clicks == 0
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.CLAIMED
    assert stored.lease_token == leased_b["lease_token"]
    assert SUBMIT_INTENT_KEY not in stored.evidence
    assert not [e for e in repo.events(attempt.id) if "checkpoint" in e.payload]

    # B, which holds the lease, submits exactly once.
    driver_b = _Driver()
    await AgentLoop(client_b, driver_b, max_steps=3, submit_settle_ms=0).run(leased_b)
    assert driver_b.clicks == 1
    done = repo.get(attempt.id)
    assert done.status is SubmissionStatus.SUBMITTED
    assert done.lease_token is None
    checkpoints = [e for e in repo.events(attempt.id) if "checkpoint" in e.payload]
    assert len(checkpoints) == 1

    for client in (client_a, client_b):
        await client.aclose()


async def test_stalled_runner_stops_at_its_next_heartbeat(stack):
    """Stalls mid-fill: the heartbeat after the step is refused, so A neither
    observes again nor reaches submit."""
    _, repo, clock, agent, new_client, attempt = stack
    agent.script = [
        FillFieldsAction(
            fills=[
                FieldAnswer(
                    selector="#email",
                    canonical_key="email",
                    value="a@b.c",
                    confidence=1.0,
                    source=AnswerSource.DETERMINISTIC_MAP,
                )
            ]
        )
    ]
    client_a, client_b = new_client(), new_client()
    driver_a = _Driver(stall_in="fill")

    [leased_a] = await client_a.lease(_RUNNER_ID, capacity=1)
    run_a = asyncio.create_task(
        AgentLoop(client_a, driver_a, max_steps=5, submit_settle_ms=0).run(leased_a)
    )
    await asyncio.wait_for(driver_a.stalled.wait(), timeout=5)
    leased_b = await _expire_and_release_to_b(clock, client_b)
    tape_before = len(repo.events(attempt.id))

    driver_a.released.set()
    await asyncio.wait_for(run_a, timeout=5)

    assert driver_a.clicks == 0
    # No further observe from A: the tape did not grow after the re-lease.
    assert len(repo.events(attempt.id)) == tape_before
    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.CLAIMED
    assert stored.lease_token == leased_b["lease_token"]

    for client in (client_a, client_b):
        await client.aclose()


async def test_every_call_under_a_stale_lease_is_refused_and_changes_nothing(stack, caplog):
    """Heartbeat, observe, submit-intent and complete: all 409 for A."""
    _, repo, clock, _, new_client, attempt = stack
    client_a, client_b = new_client(), new_client()
    await client_a.lease(_RUNNER_ID, capacity=1)
    leased_b = await _expire_and_release_to_b(clock, client_b)
    before = repo.get(attempt.id)
    tape_before = repo.events(attempt.id)
    observation = serialize_dom(_PAGE, url="https://x.test/apply", title="Apply")
    attempt_id = str(attempt.id)

    with pytest.raises(LeaseLostError) as beat:
        await client_a.heartbeat(attempt_id)
    with pytest.raises(LeaseLostError) as observe:
        await client_a.observe(attempt_id, observation)
    with pytest.raises(LeaseLostError) as intent:
        await client_a.submit_intent(attempt_id, "#go")
    with caplog.at_level(logging.WARNING, logger="hiresense.submission.domain"):
        with pytest.raises(LeaseLostError) as complete:
            await client_a.complete(attempt_id, "submitted", {"final_url": "x"})

    assert {e.value.status_code for e in (beat, observe, intent, complete)} == {409}
    # Nothing A sent landed: B's lease, status, evidence and tape are untouched.
    assert repo.get(attempt.id) == before
    assert repo.get(attempt.id).lease_token == leased_b["lease_token"]
    assert repo.events(attempt.id) == tape_before
    # The dropped outcome is logged, not silently lost.
    assert any("dropped a submitted report" in r.getMessage() for r in caplog.records)

    # B's own calls still work.
    await client_b.heartbeat(attempt_id)
    await client_b.submit_intent(attempt_id, "#go")
    assert repo.get(attempt.id).evidence[SUBMIT_INTENT_KEY]

    for client in (client_a, client_b):
        await client.aclose()


async def test_calls_without_a_lease_token_are_refused(stack):
    """A call that cannot say which lease it acts under is not trusted."""
    _, repo, _, _, new_client, attempt = stack
    holder = new_client()
    await holder.lease(_RUNNER_ID, capacity=1)
    stranger = new_client()  # never leased: sends no token
    attempt_id = str(attempt.id)

    with pytest.raises(LeaseLostError):
        await stranger.heartbeat(attempt_id)
    with pytest.raises(LeaseLostError):
        await stranger.submit_intent(attempt_id, "#go")
    with pytest.raises(LeaseLostError):
        await stranger.complete(attempt_id, "failed", {})
    assert repo.get(attempt.id).status is SubmissionStatus.CLAIMED
    assert SUBMIT_INTENT_KEY not in repo.get(attempt.id).evidence

    for client in (holder, stranger):
        await client.aclose()


async def test_the_lease_token_is_only_handed_out_by_the_lease(stack):
    _, _, _, _, new_client, attempt = stack
    client = new_client()
    [leased] = await client.lease(_RUNNER_ID, capacity=1)
    assert leased["lease_token"]
    shown = await client._http.get(f"/submission/attempts/{attempt.id}")
    listed = await client._http.get("/submission/attempts")
    assert "lease_token" not in shown.json()
    assert all("lease_token" not in a for a in listed.json())
    await client.aclose()
