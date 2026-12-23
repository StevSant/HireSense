from __future__ import annotations

import enum


class InterviewOutcome(str, enum.Enum):
    """PENDING until the candidate records how the round went."""

    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    CANCELLED = "cancelled"
