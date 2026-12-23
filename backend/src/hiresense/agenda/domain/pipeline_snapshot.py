from __future__ import annotations

from pydantic import BaseModel


class PipelineSnapshot(BaseModel):
    """The few pipeline numbers worth seeing every day."""

    applied_last_7_days: int
    weekly_goal: int
    active: int
    interviewing: int
    offers: int
