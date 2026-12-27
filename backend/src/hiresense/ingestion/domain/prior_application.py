from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class PriorApplication(BaseModel):
    """The candidate's latest application to the company behind a listed job."""

    title: str
    status: str
    applied_at: datetime | None = None
