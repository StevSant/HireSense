from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException

from hiresense.identity.api.dependencies import enforce_expensive_rate_limit, require_auth
from hiresense.outreach.api.dependencies import get_outreach_service
from hiresense.outreach.api.schemas import (
    GenerateRequest,
    GenerateResponse,
    RecordRequest,
    SendRequest,
)
from hiresense.outreach.domain import (
    EmailUnavailableError,
    OutreachEvent,
    OutreachNudge,
    OutreachService,
    RecipientNotAllowedError,
)
from hiresense.outreach.domain.message_generator import OutreachUnavailableError
from hiresense.shared.kernel import Page, PageParams, get_wide_page_params

router = APIRouter(prefix="/outreach", tags=["outreach"], dependencies=[Depends(require_auth)])


@router.post(
    "/generate",
    response_model=GenerateResponse,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def generate(
    body: GenerateRequest, service: OutreachService = Depends(get_outreach_service)
) -> GenerateResponse:
    try:
        message = await service.generate(
            body.application_id,
            contact_name=body.contact_name,
            channel=body.channel,
            audience=body.audience,
            video_url=str(body.video_url) if body.video_url else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OutreachUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Outreach generation unavailable") from exc
    return GenerateResponse(message=message)


@router.post("/record", response_model=OutreachEvent, status_code=201)
def record(
    body: RecordRequest, service: OutreachService = Depends(get_outreach_service)
) -> OutreachEvent:
    try:
        return service.record(
            body.application_id,
            kind=body.kind,
            message=body.message,
            contact_name=body.contact_name,
            channel=body.channel,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/send",
    response_model=OutreachEvent,
    status_code=201,
    dependencies=[Depends(enforce_expensive_rate_limit)],
)
async def send(
    body: SendRequest, service: OutreachService = Depends(get_outreach_service)
) -> OutreachEvent:
    try:
        return await service.send(
            body.application_id,
            to=body.to,
            subject=body.subject,
            message=body.message,
            contact_name=body.contact_name,
            channel=body.channel,
        )
    except RecipientNotAllowedError as exc:
        # Subclass of ValueError, so this must precede the generic ValueError arm.
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmailUnavailableError as exc:
        raise HTTPException(
            status_code=503, detail="Outreach email sending is not configured"
        ) from exc


@router.get("/events", response_model=Page[OutreachEvent])
def list_events(
    application_id: uuid.UUID,
    page: PageParams = Depends(get_wide_page_params),
    service: OutreachService = Depends(get_outreach_service),
) -> Page[OutreachEvent]:
    rows = service.list_for(application_id, limit=page.limit, offset=page.offset)
    return Page[OutreachEvent].of(rows, total=service.count_for(application_id), params=page)


@router.post("/nudge", response_model=list[OutreachNudge])
def nudge(service: OutreachService = Depends(get_outreach_service)) -> list[OutreachNudge]:
    return service.due_followups()
