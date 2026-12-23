from __future__ import annotations

import enum


class InterviewKind(str, enum.Enum):
    RECRUITER_SCREEN = "recruiter_screen"
    HIRING_MANAGER = "hiring_manager"
    TECHNICAL = "technical"
    TAKE_HOME = "take_home"
    SYSTEM_DESIGN = "system_design"
    BEHAVIORAL = "behavioral"
    FINAL = "final"
    OTHER = "other"
