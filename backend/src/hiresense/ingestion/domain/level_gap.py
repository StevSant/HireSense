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
# The posting saying what the role itself is. A bare "junior" or "associate" in the
# body is usually about teammates to mentor, a degree or a certificate.
_ENTRY_LEVEL_ROLE = re.compile(
    r"\bentry[ -]level (?:[\w-]+ ){0,3}(?:role|position|opportunity|job|engineer|developer)\b"
    r"|\b(?:looking for|looking to hire|seeking|buscamos|busca)\b[^.\n]{0,40}?"
    r"\b(?:junior|jr|entry[ -]level|trainee)\b",
    re.I,
)
_NOT_ABOUT_THE_ROLE = re.compile(r"\b(?:not|mentor\w*|coach\w*|guid\w+|train(?:ing)?)\b", re.I)
# Years that belong to the company, not to the requirements.
_COMPANY_HISTORY = re.compile(r"\b(?:our (?!ideal)|founders?|combined|we have|we've)", re.I)


def level_gap(candidate: SeniorityLevel, title: str, description: str) -> int:
    """How many levels a role sits above the candidate; 0 when either is unclear."""
    return levels_above(candidate, role_level(title, description))


def role_level(title: str, description: str) -> SeniorityLevel:
    """The level a role is for, from its title, else from the years required.

    The body's other seniority words are ignored, as "work with senior engineers"
    says nothing, unless it plainly calls the role itself junior or entry-level.
    """
    role = detect_seniority(_LEVEL_FREE_TITLE.sub("", title))
    if role is not SeniorityLevel.UNKNOWN:
        return role
    years = required_years(description)
    if years >= _SENIOR_YEARS:
        return SeniorityLevel.SENIOR
    if years >= _MID_YEARS:
        return SeniorityLevel.MID
    if years > 0 or _calls_itself_entry_level(description):
        return SeniorityLevel.JUNIOR
    return SeniorityLevel.UNKNOWN


def _calls_itself_entry_level(description: str) -> bool:
    # Most postings never say it, and splitting sentences is slow over a corpus.
    if not _ENTRY_LEVEL_ROLE.search(description):
        return False
    return any(
        _ENTRY_LEVEL_ROLE.search(sentence) and not _NOT_ABOUT_THE_ROLE.search(sentence)
        for sentence in _SENTENCE.split(description)
    )


def levels_above(candidate: SeniorityLevel, role: SeniorityLevel) -> int:
    """How many levels ``role`` sits above ``candidate``; 0 when either is unknown."""
    if SeniorityLevel.UNKNOWN in (candidate, role):
        return 0
    return max(0, _ORDER.index(role) - _ORDER.index(candidate))


def required_years(description: str) -> int:
    """The least years of experience a posting asks for; 0 when it states none."""
    # Most postings state no years, and splitting sentences is slow over a corpus.
    if not _MENTIONS_YEARS.search(description) or _BEGINNERS_WELCOME.search(description):
        return 0
    stated = [s for s in _SENTENCE.split(description) if _MENTIONS_YEARS.search(s)]
    return extract_min_years("\n".join(s for s in stated if not _COMPANY_HISTORY.search(s))) or 0
