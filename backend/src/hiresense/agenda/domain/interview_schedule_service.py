from __future__ import annotations

import uuid as uuid_mod
from collections.abc import Callable
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from hiresense.agenda.domain.calendar_export import render_calendar
from hiresense.agenda.domain.interview_outcome import InterviewOutcome
from hiresense.agenda.domain.interview_round import InterviewRound
from hiresense.shared.kernel.exceptions import ConflictError, NotFoundError
from hiresense.tracking.domain.models import ApplicationStatus

if TYPE_CHECKING:
    from hiresense.agenda.ports import InterviewRoundRepositoryPort

_CLOSED_STATUSES = {ApplicationStatus.ACCEPTED.value, ApplicationStatus.REJECTED.value}
_PRE_INTERVIEW_STATUSES = {ApplicationStatus.SAVED.value, ApplicationStatus.APPLIED.value}


class InterviewScheduleService:
    """Interview rounds per application, plus their calendar export."""

    def __init__(
        self,
        *,
        rounds: InterviewRoundRepositoryPort,
        tracking_service: Any,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._rounds = rounds
        self._tracking = tracking_service
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    async def schedule(self, interview: InterviewRound) -> InterviewRound:
        """Book a round, moving the application to `interviewing` if needed."""
        app = self._tracking.get(interview.application_id)  # NotFoundError when missing
        if app.status in _CLOSED_STATUSES:
            raise ConflictError(f"This application is already {app.status}")
        saved = self._rounds.add(interview)
        if app.status in _PRE_INTERVIEW_STATUSES:
            await self._tracking.update_status(
                interview.application_id, ApplicationStatus.INTERVIEWING
            )
        return saved

    def list_for(self, application_id: uuid_mod.UUID) -> list[InterviewRound]:
        return self._rounds.list_for(application_id)

    def update(self, round_id: uuid_mod.UUID, changes: dict[str, Any]) -> InterviewRound:
        updated = self._rounds.update(round_id, changes)
        if updated is None:
            raise NotFoundError(f"Interview {round_id} not found")
        return updated

    def remove(self, round_id: uuid_mod.UUID) -> None:
        if not self._rounds.delete(round_id):
            raise NotFoundError(f"Interview {round_id} not found")

    def export_one(self, round_id: uuid_mod.UUID) -> str:
        interview = self._rounds.get(round_id)
        if interview is None:
            raise NotFoundError(f"Interview {round_id} not found")
        return self._export([interview])

    def export_upcoming(self) -> str:
        now = self._clock()
        return self._export(
            [
                r
                for r in self._rounds.list_all()
                if r.outcome is InterviewOutcome.PENDING and r.ends_at >= now
            ]
        )

    def _export(self, rounds: list[InterviewRound]) -> str:
        labelled = []
        for interview in rounds:
            try:
                app = self._tracking.get(interview.application_id)
            except NotFoundError:
                continue
            labelled.append((interview, app.title, app.company))
        return render_calendar(labelled, generated_at=self._clock())
