"""A runner that dies after a live submit click must not submit twice (#269).

End to end through the real stack: AgentLoop -> SubmissionClient -> /submission
routes -> SubmissionService -> SQL repository. Only the browser is faked. The
runner "dies" by raising out of the click, which leaves the attempt leased and
never completed -- exactly what a killed process leaves behind.
"""

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.identity.api.dependencies import require_admin, require_auth
from hiresense.runner import AgentLoop, SubmissionClient, serialize_dom
from hiresense.shared.infrastructure import registry  # noqa: F401
from hiresense.shared.infrastructure.database import Base
from hiresense.submission.api import SubmissionProvider
from hiresense.submission.api import router as submission_router
from hiresense.submission.api.dependencies import get_submission_provider
from hiresense.submission.domain import (
    SUBMIT_CLICKED_KEY,
    SUBMIT_INTENT_KEY,
    AgentContext,
    ResubmitConfirmationRequired,
    SubmissionEventKind,
    SubmissionService,
    SubmissionStatus,
    SubmitAction,
)
from hiresense.submission.infrastructure import SubmissionRepositoryImpl

_LEASE_SECONDS = 60
_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<label for="email">Email</label><input id="email" type="email" value="a@b.c">'
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)
_THANKS = "<html><body><h1>Thank you for applying</h1></body></html>"


class _RunnerKilled(Exception):
    """Stands in for the runner process dying mid-step."""


class _Driver:
    def __init__(self, *, die_on_click: bool) -> None:
        self.die_on_click = die_on_click
        self.clicks = 0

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
        pass

    async def upload(self, selector, path):
        pass

    async def click(self, selector):
        self.clicks += 1
        if self.die_on_click:
            raise _RunnerKilled("the runner process died right after the click")

    async def describe_target(self, selector):
        fields = serialize_dom(await self.html(), url=await self.url())["fields"]
        matches = [f for f in fields if f["selector"] == selector]
        if len(matches) != 1:
            return {"count": len(matches), "label": None, "field_type": None}
        return {"count": 1, "label": matches[0]["label"], "field_type": matches[0]["field_type"]}

    async def control_detached(self, selector):
        return True


class _Agent:
    def __init__(self, dry_run: bool) -> None:
        self.dry_run = dry_run

    async def next_action(self, *, observation, context):
        return SubmitAction(selector="#go", dry_run=self.dry_run)


class _Bank:
    async def remember(self, answers):
        pass


class _ContextBuilder:
    async def build(self, attempt):
        return AgentContext()


class _Notifier:
    def __init__(self) -> None:
        self.escalations = []

    async def notify_submission_escalations(self, attempts):
        self.escalations.extend(attempts)
        return True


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
    notifier = _Notifier()

    def build(*, dry_run: bool):
        service = SubmissionService(
            repo,
            _Agent(dry_run),
            _Bank(),
            daily_cap=10,
            lease_seconds=_LEASE_SECONDS,
            max_attempts=5,
            clock=clock,
            notifier=notifier,
        )
        app = FastAPI()
        provider = SubmissionProvider(service=service, repo=repo, context_builder=_ContextBuilder())
        app.dependency_overrides[get_submission_provider] = lambda: provider
        app.dependency_overrides[require_auth] = lambda: {"sub": "u"}
        app.dependency_overrides[require_admin] = lambda: {"sub": "admin"}
        app.include_router(submission_router)

        client = SubmissionClient("http://t", token="")
        client._http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://t"
        )
        return service, client

    return build, repo, clock, notifier


def _enqueue(service):
    return service.enqueue(
        application_id=uuid.uuid4(),
        job_id="job-1",
        packet_id=uuid.uuid4(),
        channel="ats_form",
        target_url="https://x.test/apply",
    )


async def test_crash_after_live_submit_click_escalates_instead_of_requeuing(stack):
    build, repo, clock, notifier = stack
    service, client = build(dry_run=False)
    attempt = _enqueue(service)
    driver = _Driver(die_on_click=True)
    try:
        leased = await client.lease("runner-1", capacity=1)
        assert [a["id"] for a in leased] == [str(attempt.id)]

        loop = AgentLoop(client, driver, max_steps=3, submit_settle_ms=0)
        with pytest.raises(_RunnerKilled):
            await loop.run(leased[0])
        assert driver.clicks == 1
        # The checkpoint landed before the click.
        assert repo.get(attempt.id).evidence[SUBMIT_INTENT_KEY]

        # The lease runs out; the next runner's poll sweeps it.
        clock.now += timedelta(seconds=_LEASE_SECONDS * 10)
        assert await client.lease("runner-2", capacity=5) == []
    finally:
        await client.aclose()

    stored = repo.get(attempt.id)
    assert stored.status is SubmissionStatus.ESCALATED
    assert stored.evidence[SUBMIT_CLICKED_KEY] is True
    assert "employer's site" in stored.escalation_reason
    assert stored.escalated_fields == []
    assert stored.attempt_no == 1
    assert [a.id for a in notifier.escalations] == [attempt.id]

    tape = repo.events(attempt.id)
    checkpoints = [e for e in tape if e.payload.get("checkpoint") == SUBMIT_INTENT_KEY]
    assert len(checkpoints) == 1
    assert tape[-1].kind is SubmissionEventKind.ESCALATE

    # The #265 resume guard applies: no silent second submission.
    with pytest.raises(ResubmitConfirmationRequired):
        await service.resume(attempt.id, {})
    assert repo.get(attempt.id).status is SubmissionStatus.ESCALATED


async def test_dry_run_never_sets_the_checkpoint(stack):
    build, repo, _, notifier = stack
    service, client = build(dry_run=True)
    attempt = _enqueue(service)
    driver = _Driver(die_on_click=True)
    try:
        leased = await client.lease("runner-1", capacity=1)
        await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(leased[0])
    finally:
        await client.aclose()

    stored = repo.get(attempt.id)
    assert driver.clicks == 0
    assert stored.status is SubmissionStatus.SUBMITTED
    assert stored.evidence["dry_run"] is True
    assert SUBMIT_INTENT_KEY not in stored.evidence
    assert SUBMIT_CLICKED_KEY not in stored.evidence
    assert not [e for e in repo.events(attempt.id) if "checkpoint" in e.payload]
    assert notifier.escalations == []
