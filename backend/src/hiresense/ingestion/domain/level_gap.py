from __future__ import annotations

from hiresense.ingestion.domain.seniority import (
    SeniorityLevel,
    detect_seniority,
    extract_min_years,
)

_ORDER = (
    SeniorityLevel.INTERN,
    SeniorityLevel.JUNIOR,
    SeniorityLevel.MID,
    SeniorityLevel.SENIOR,
    SeniorityLevel.LEAD,
)
_SENIOR_YEARS = 5
_MID_YEARS = 2


def level_gap(candidate: SeniorityLevel, title: str, description: str) -> int:
    """How many levels a role sits above the candidate; 0 when either is unclear.

    Reads the level from the title, else from the years required. The body's own
    seniority words are ignored: "work with senior engineers" says nothing.
    """
    role = detect_seniority(title)
    if role is SeniorityLevel.UNKNOWN:
        years = extract_min_years(description) or 0
        if years >= _SENIOR_YEARS:
            role = SeniorityLevel.SENIOR
        elif years >= _MID_YEARS:
            role = SeniorityLevel.MID
    if SeniorityLevel.UNKNOWN in (candidate, role):
        return 0
    return max(0, _ORDER.index(role) - _ORDER.index(candidate))
