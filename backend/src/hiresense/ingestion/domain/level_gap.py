from __future__ import annotations

import re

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
# A job title at some AI labs for every engineer, whatever their level.
_LEVEL_FREE_TITLE = re.compile(r"\bmember of (?:the )?technical staff\b", re.I)
_BEGINNERS_WELCOME = re.compile(r"\b(?:entry[ -]level|new grads?|recent graduates?)\b", re.I)
# Years that belong to the company, not to the requirements.
_COMPANY_HISTORY = re.compile(r"\b(?:our (?!ideal)|founders?|combined|we have|we've)", re.I)


def level_gap(candidate: SeniorityLevel, title: str, description: str) -> int:
    """How many levels a role sits above the candidate; 0 when either is unclear.

    Reads the level from the title, else from the years required. The body's own
    seniority words are ignored: "work with senior engineers" says nothing.
    """
    role = detect_seniority(_LEVEL_FREE_TITLE.sub("", title))
    if role is SeniorityLevel.UNKNOWN:
        years = _required_years(description)
        if years >= _SENIOR_YEARS:
            role = SeniorityLevel.SENIOR
        elif years >= _MID_YEARS:
            role = SeniorityLevel.MID
    if SeniorityLevel.UNKNOWN in (candidate, role):
        return 0
    return max(0, _ORDER.index(role) - _ORDER.index(candidate))


def _required_years(description: str) -> int:
    if _BEGINNERS_WELCOME.search(description):
        return 0
    sentences = re.split(r"(?<=[.!?])\s|\n", description)
    return extract_min_years("\n".join(s for s in sentences if not _COMPANY_HISTORY.search(s))) or 0
