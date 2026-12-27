from __future__ import annotations

from dataclasses import dataclass

from hiresense.ingestion.domain.seniority import SeniorityLevel


@dataclass(frozen=True)
class JobSignals:
    """What a posting asks for, independent of who is applying."""

    level: SeniorityLevel
    title_skills: frozenset[str]
    skills: frozenset[str]
