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
_SENTENCE = re.compile(r"(?<=[.!?])\s|\n")
_MENTIONS_YEARS = re.compile(r"\d\s*(?:\+\s*)?(?:years?|yrs?|años)\b", re.I)
# A job title at some AI labs for every engineer, whatever their level.
_LEVEL_FREE_TITLE = re.compile(r"\bmember of (?:the )?technical staff\b", re.I)
_BEGINNERS_WELCOME = re.compile(r"\b(?:entry[ -]level|new grads?|recent graduates?)\b", re.I)
# Years that belong to the company, not to the requirements.
_COMPANY_HISTORY = re.compile(r"\b(?:our (?!ideal)|founders?|combined|we have|we've)", re.I)


def level_gap(candidate: SeniorityLevel, title: str, description: str) -> int:
    """How many levels a role sits above the candidate; 0 when either is unclear."""
    return levels_above(candidate, role_level(title, description))


def role_level(title: str, description: str) -> SeniorityLevel:
    """The level a role is for, from its title, else from the years required.

    The body's own seniority words are ignored: "work with senior engineers"
    says nothing.
    """
    role = detect_seniority(_LEVEL_FREE_TITLE.sub("", title))
    if role is not SeniorityLevel.UNKNOWN:
        return role
    years = _required_years(description)
    if years >= _SENIOR_YEARS:
        return SeniorityLevel.SENIOR
    if years >= _MID_YEARS:
        return SeniorityLevel.MID
    return SeniorityLevel.UNKNOWN


def levels_above(candidate: SeniorityLevel, role: SeniorityLevel) -> int:
    """How many levels ``role`` sits above ``candidate``; 0 when either is unknown."""
    if SeniorityLevel.UNKNOWN in (candidate, role):
        return 0
    return max(0, _ORDER.index(role) - _ORDER.index(candidate))


def _required_years(description: str) -> int:
    # Most postings state no years, and splitting sentences is slow over a corpus.
    if not _MENTIONS_YEARS.search(description) or _BEGINNERS_WELCOME.search(description):
        return 0
    stated = [s for s in _SENTENCE.split(description) if _MENTIONS_YEARS.search(s)]
    return extract_min_years("\n".join(s for s in stated if not _COMPANY_HISTORY.search(s))) or 0
