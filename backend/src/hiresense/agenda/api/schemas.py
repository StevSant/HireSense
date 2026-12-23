from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from hiresense.agenda.domain import AgendaItemKind, InterviewKind, InterviewOutcome

Duration = Annotated[int, Field(ge=5, le=24 * 60)]
Location = Annotated[str, Field(max_length=2048)]
Interviewer = Annotated[str, Field(max_length=255)]
Notes = Annotated[str, Field(max_length=20_000)]


class SnoozeRequest(BaseModel):
    application_id: uuid.UUID
    kind: AgendaItemKind
    days: int = Field(ge=1, le=90)


class ScheduleInterviewRequest(BaseModel):
    application_id: uuid.UUID
    kind: InterviewKind = InterviewKind.OTHER
    # Aware on purpose: a naive time would be silently read as UTC and put the
    # interview hours away from when it really is.
    scheduled_at: AwareDatetime
    duration_minutes: Duration = 60
    location: Location | None = None
    interviewer: Interviewer | None = None
    notes: Notes | None = None


class UpdateInterviewRequest(BaseModel):
    """Partial update: only the fields present in the body change."""

    kind: InterviewKind | None = None
    scheduled_at: AwareDatetime | None = None
    duration_minutes: Duration | None = None
    location: Location | None = None
    interviewer: Interviewer | None = None
    notes: Notes | None = None
    outcome: InterviewOutcome | None = None

    @field_validator("kind", "scheduled_at", "duration_minutes", "outcome")
    @classmethod
    def reject_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("must not be null")
        return value
