from __future__ import annotations

from enum import StrEnum


class OutreachAudience(StrEnum):
    """Who the message is for, which decides what it should lead with."""

    HIRING_TEAM = "hiring_team"
    FOUNDER = "founder"
