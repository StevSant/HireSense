from __future__ import annotations

import uuid as uuid_mod

from fastapi import APIRouter, Depends, Response

from hiresense.agenda.api.dependencies import get_agenda_service, get_schedule_service
from hiresense.agenda.api.schemas import (
    ScheduleInterviewRequest,
    SnoozeRequest,
    UpdateInterviewRequest,
)
from hiresense.agenda.domain import (
    Agenda,
    AgendaService,
    InterviewRound,
    InterviewScheduleService,
)
from hiresense.identity.api.dependencies import require_auth

router = APIRouter(prefix="/agenda", tags=["agenda"], dependencies=[Depends(require_auth)])


def _calendar_response(content: str, filename: str) -> Response:
    return Response(
        content=content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("", response_model=Agenda)
def get_agenda(service: AgendaService = Depends(get_agenda_service)) -> Agenda:
    """What the candidate should act on now, most pressing first."""
    return service.build()


@router.post("/snooze", status_code=204)
def snooze_item(
    request: SnoozeRequest, service: AgendaService = Depends(get_agenda_service)
) -> Response:
    service.snooze(request.application_id, request.kind, request.days)
    return Response(status_code=204)


@router.get("/interviews", response_model=list[InterviewRound])
def list_interviews(
    application_id: uuid_mod.UUID,
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> list[InterviewRound]:
    return service.list_for(application_id)


@router.post("/interviews", response_model=InterviewRound, status_code=201)
async def schedule_interview(
    request: ScheduleInterviewRequest,
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> InterviewRound:
    return await service.schedule(InterviewRound(id=uuid_mod.uuid4(), **request.model_dump()))


@router.get("/interviews/calendar.ics")
def export_upcoming(
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> Response:
    return _calendar_response(service.export_upcoming(), "interviews.ics")


@router.get("/interviews/{interview_id}/calendar.ics")
def export_interview(
    interview_id: uuid_mod.UUID,
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> Response:
    return _calendar_response(service.export_one(interview_id), f"interview_{interview_id}.ics")


@router.patch("/interviews/{interview_id}", response_model=InterviewRound)
def update_interview(
    interview_id: uuid_mod.UUID,
    request: UpdateInterviewRequest,
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> InterviewRound:
    return service.update(interview_id, request.model_dump(exclude_unset=True))


@router.delete("/interviews/{interview_id}", status_code=204)
def delete_interview(
    interview_id: uuid_mod.UUID,
    service: InterviewScheduleService = Depends(get_schedule_service),
) -> Response:
    service.remove(interview_id)
    return Response(status_code=204)
