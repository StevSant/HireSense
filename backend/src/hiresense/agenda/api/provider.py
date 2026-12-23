from __future__ import annotations

from hiresense.agenda.domain import AgendaService, InterviewScheduleService


class AgendaProvider:
    def __init__(
        self, *, agenda_service: AgendaService, schedule_service: InterviewScheduleService
    ) -> None:
        self._agenda_service = agenda_service
        self._schedule_service = schedule_service

    def get_agenda_service(self) -> AgendaService:
        return self._agenda_service

    def get_schedule_service(self) -> InterviewScheduleService:
        return self._schedule_service
