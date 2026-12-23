from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgendaPolicy:
    """Thresholds that decide when an application needs attention."""

    followup_days: int
    no_response_days: int
    apply_after_days: int
    interview_horizon_days: int
    stale_posting_days: int
    weekly_goal: int
