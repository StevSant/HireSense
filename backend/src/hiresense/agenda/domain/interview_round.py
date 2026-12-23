from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime, timedelta

from pydantic import BaseModel

from hiresense.agenda.domain.interview_kind import InterviewKind
from hiresense.agenda.domain.interview_outcome import InterviewOutcome


class InterviewRound(BaseModel):
    """One scheduled conversation with an employer (pure domain model)."""

    id: uuid_mod.UUID
    application_id: uuid_mod.UUID
    kind: InterviewKind = InterviewKind.OTHER
    scheduled_at: datetime
    duration_minutes: int = 60
    # A meeting link or a street address — whatever gets the candidate there.
    location: str | None = None
    interviewer: str | None = None
    notes: str | None = None
    outcome: InterviewOutcome = InterviewOutcome.PENDING

    @property
    def ends_at(self) -> datetime:
        return self.scheduled_at + timedelta(minutes=self.duration_minutes)
