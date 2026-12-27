from __future__ import annotations

import uuid

from pydantic import BaseModel, EmailStr, HttpUrl

from hiresense.outreach.domain import (
    OutreachAudience,
    OutreachEvent,
    OutreachEventKind,
    OutreachNudge,
)


class GenerateRequest(BaseModel):
    application_id: uuid.UUID
    contact_name: str | None = None
    channel: str | None = None
    audience: OutreachAudience = OutreachAudience.HIRING_TEAM
    video_url: HttpUrl | None = None


class GenerateResponse(BaseModel):
    message: str


class RecordRequest(BaseModel):
    application_id: uuid.UUID
    kind: OutreachEventKind
    message: str | None = None
    contact_name: str | None = None
    channel: str | None = None


class SendRequest(BaseModel):
    application_id: uuid.UUID
    to: EmailStr
    subject: str
    message: str
    contact_name: str | None = None
    channel: str = "email"


__all__ = [
    "GenerateRequest",
    "GenerateResponse",
    "OutreachEvent",
    "OutreachNudge",
    "RecordRequest",
    "SendRequest",
]
