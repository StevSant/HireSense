from __future__ import annotations

import enum


class AgendaPriority(str, enum.Enum):
    URGENT = "urgent"
    NORMAL = "normal"
    LOW = "low"
