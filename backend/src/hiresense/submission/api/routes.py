from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from hiresense.identity.api.dependencies import require_admin, require_auth
from hiresense.submission.api.dependencies import get_submission_provider
from hiresense.submission.api.lease_token_header import LEASE_TOKEN_HEADER
from hiresense.submission.api.provider import SubmissionProvider
from hiresense.submission.api.schemas import (
    CompleteRequest,
    EnqueueRequest,
    LeasedAttempt,
    LeaseRequest,
    ObserveRequest,
    ResumeRequest,
    SubmitIntentRequest,
)
from hiresense.submission.domain import (
    AgentContext,
    AttemptAlreadyFinished,
    AttemptChangedWhileResuming,
    AttemptNotEscalated,
    AttemptNotFound,
    AttemptNotLeased,
    ResubmitConfirmationRequired,
    SubmissionAttempt,
    SubmissionEvent,
    SubmissionStatus,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/submission", tags=["submission"], dependencies=[Depends(require_auth)])

# The fencing token of the caller's lease (#277). Optional at the HTTP layer so
# a call without one is refused as "not your lease" (409, which the runner
# treats as stop) rather than rejected as malformed (422).
LeaseToken = Annotated[str | None, Header(alias=LEASE_TOKEN_HEADER)]


@router.post("/lease", response_model=list[LeasedAttempt])
async def lease(
    body: LeaseRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
) -> list[LeasedAttempt]:
    """Claim queued attempts for one runner. Expired leases are swept first so
    a crashed runner's work is picked up rather than stranded -- except one
    that died after its submit checkpoint, which is escalated instead.

    Each attempt comes with a fresh `lease_token`. Every later runner call for
    it (heartbeat, observe, submit-intent, complete) must send that token in
    the `X-Lease-Token` header, and is refused with 409 once the lease is no
    longer the caller's."""
    service = provider.get_service()
    await service.sweep_expired()
    leased = await asyncio.to_thread(service.lease, body.runner_id, body.capacity)
    return [LeasedAttempt.model_validate(attempt, from_attributes=True) for attempt in leased]


@router.get("/attempts", response_model=list[SubmissionAttempt])
def list_attempts(
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    status: SubmissionStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[SubmissionAttempt]:
    return provider.get_repo().list(status=status, limit=limit)


@router.get("/attempts/{attempt_id}", response_model=SubmissionAttempt)
def get_attempt(
    attempt_id: uuid.UUID,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
) -> SubmissionAttempt:
    attempt = provider.get_repo().get(attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Submission attempt not found")
    return attempt


@router.get("/attempts/{attempt_id}/events", response_model=list[SubmissionEvent])
def list_events(
    attempt_id: uuid.UUID,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
) -> list[SubmissionEvent]:
    """The audit tape: every field the agent filled and why."""
    if provider.get_repo().get(attempt_id) is None:
        raise HTTPException(status_code=404, detail="Submission attempt not found")
    return provider.get_repo().events(attempt_id)


@router.post("/attempts/{attempt_id}/observe")
async def observe(
    attempt_id: uuid.UUID,
    body: ObserveRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    lease_token: LeaseToken = None,
) -> Any:
    """Runner posts what it sees; the server decides the next action.

    The decision lives here, not in the runner, so the LLM key, the candidate's
    profile, and the grounding rule never leave the backend.

    409 means the caller no longer holds the attempt (resumed, abandoned,
    escalated, swept, or re-leased to another runner): nothing was changed and
    the runner must stop. 404 means only that the attempt does not exist: an
    action the form agent could not build escalates the attempt (the runner
    gets an `escalate` action and stops), and any other failure is a 5xx, never
    a 404 that would leave the attempt in progress.
    """
    repo = provider.get_repo()
    attempt = repo.get(attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Submission attempt not found")

    builder = provider.get_context_builder()
    context = await builder.build(attempt) if builder is not None else AgentContext()
    try:
        action = await provider.get_service().observe(
            attempt_id, body.observation, context, lease_token=lease_token
        )
    except AttemptNotLeased as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AttemptNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return action.model_dump(mode="json")


@router.post("/attempts/{attempt_id}/heartbeat", response_model=SubmissionAttempt)
def heartbeat(
    attempt_id: uuid.UUID,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    lease_token: LeaseToken = None,
) -> SubmissionAttempt:
    """Extend the runner's lease. 409 means the caller no longer holds the
    attempt (resumed, abandoned, escalated, swept, or re-leased to another
    runner): nothing was changed and the runner must stop working on it."""
    try:
        attempt = provider.get_service().heartbeat(attempt_id, lease_token=lease_token)
    except AttemptNotLeased as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if attempt is None:
        raise HTTPException(status_code=404, detail="Submission attempt not found")
    return attempt


@router.post("/attempts/{attempt_id}/submit-intent", response_model=SubmissionAttempt)
def submit_intent(
    attempt_id: uuid.UUID,
    body: SubmitIntentRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    lease_token: LeaseToken = None,
) -> SubmissionAttempt:
    """The runner is about to click a LIVE submit control.

    Recorded before the click so a runner that dies before `/complete` leaves
    an attempt the lease sweep escalates rather than re-queues. 409 means the
    attempt is no longer under this runner's lease and must not be submitted.
    """
    try:
        return provider.get_service().record_submit_intent(
            attempt_id, selector=body.selector, lease_token=lease_token
        )
    except AttemptNotLeased as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/attempts/{attempt_id}/complete", response_model=SubmissionAttempt)
async def complete(
    attempt_id: uuid.UUID,
    body: CompleteRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    lease_token: LeaseToken = None,
) -> SubmissionAttempt:
    """The runner's outcome for an attempt it holds. 409 means it no longer
    holds it (abandoned, resumed, swept, or re-leased to another runner): the
    outcome was dropped and logged, and nothing changed."""
    try:
        return await provider.get_service().report_outcome(
            attempt_id, status=body.status, evidence=body.evidence, lease_token=lease_token
        )
    except AttemptNotLeased as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/attempts/{attempt_id}/resume", response_model=SubmissionAttempt)
async def resume(
    attempt_id: uuid.UUID,
    body: ResumeRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
) -> SubmissionAttempt:
    """Supply the answers the agent could not ground, and re-queue the attempt.

    409 when it cannot be resumed now: it is not escalated, it may already
    have been submitted and `confirm_resubmit` is missing, or it changed while
    being resumed (refresh and retry). The detail says which."""
    try:
        return await provider.get_service().resume(
            attempt_id, body.answers, confirm_resubmit=body.confirm_resubmit
        )
    except (
        AttemptChangedWhileResuming,
        AttemptNotEscalated,
        ResubmitConfirmationRequired,
    ) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/attempts/{attempt_id}/abandon", response_model=SubmissionAttempt)
def abandon(
    attempt_id: uuid.UUID,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
) -> SubmissionAttempt:
    """Stop the attempt for good. 409 when it already finished (submitted,
    failed or abandoned): nothing was changed."""
    try:
        return provider.get_service().abandon(attempt_id)
    except AttemptAlreadyFinished as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/enqueue", response_model=SubmissionAttempt, status_code=201)
def enqueue(
    body: EnqueueRequest,
    provider: Annotated[SubmissionProvider, Depends(get_submission_provider)],
    _admin: Annotated[dict, Depends(require_admin)],
) -> SubmissionAttempt:
    """Manually queue one application. Rejects with 409 when the daily cap is
    spent or the application already has a live attempt."""
    attempt = provider.get_service().enqueue(
        application_id=body.application_id,
        job_id=body.job_id,
        packet_id=body.packet_id,
        channel=body.channel,
        target_url=body.target_url,
    )
    if attempt is None:
        raise HTTPException(
            status_code=409,
            detail="Daily submission cap reached, or this application already has a live attempt",
        )
    return attempt
