from __future__ import annotations

from hiresense.ingestion.domain.job_signals.generic_skills import GENERIC_SKILLS
from hiresense.ingestion.domain.job_signals.job_signals import JobSignals

_TITLE_WEIGHT = 3.0
_GENERIC_WEIGHT = 0.3
# Added to the total asked for, so a posting naming one shared technology does
# not score as a perfect match.
_THIN_EVIDENCE = 2.0


def skill_demand_score(signals: JobSignals, known: frozenset[str]) -> float:
    """Share of what a posting asks for that the candidate has, in [0, 1].

    Counting the candidate's own skills instead let any long posting reach 100%
    with four mentions, however many other technologies it required.
    """
    asked = {
        skill: _TITLE_WEIGHT
        if skill in signals.title_skills
        else _GENERIC_WEIGHT
        if skill in GENERIC_SKILLS
        else 1.0
        for skill in signals.skills
    }
    if not asked:
        return 0.0
    matched = sum(weight for skill, weight in asked.items() if skill in known)
    return matched / (sum(asked.values()) + _THIN_EVIDENCE)
