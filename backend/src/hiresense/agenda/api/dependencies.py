from __future__ import annotations

from fastapi import Request

from hiresense.agenda.domain import AgendaService, InterviewScheduleService


def get_agenda_service(request: Request) -> AgendaService:
    return request.app.state.agenda.get_agenda_service()


def get_schedule_service(request: Request) -> InterviewScheduleService:
    return request.app.state.agenda.get_schedule_service()
