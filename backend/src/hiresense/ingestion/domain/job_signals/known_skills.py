from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache

from hiresense.ingestion.domain.job_signals.find_skills import CASED_SKILLS, find_skills
from hiresense.shared.kernel import normalize_skill


def known_skills(candidate_skills: Iterable[str]) -> frozenset[str]:
    """The candidate skills a posting can be checked for, in canonical spelling."""
    return _known_skills(frozenset(candidate_skills))


@lru_cache(maxsize=16)
def _known_skills(candidate_skills: frozenset[str]) -> frozenset[str]:
    found: set[str] = set()
    for skill in candidate_skills:
        found |= find_skills(skill)
        # A profile lists skills on purpose, so a lowercase "go" is the language here.
        if (name := normalize_skill(skill)) in CASED_SKILLS:
            found.add(name)
    return frozenset(found)
