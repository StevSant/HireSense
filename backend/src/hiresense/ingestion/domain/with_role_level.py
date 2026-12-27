from __future__ import annotations

from hiresense.ingestion.domain.job_signals import read_job_signals
from hiresense.ingestion.domain.level_gap import levels_above, required_years
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.posting_text import plain_posting_text
from hiresense.ingestion.domain.seniority import SeniorityLevel


def with_role_level(job: NormalizedJob, candidate_level: SeniorityLevel) -> NormalizedJob:
    """Attach the level a role is for and how it compares with the candidate's."""
    level = read_job_signals(job).level
    known = level is not SeniorityLevel.UNKNOWN
    comparable = known and candidate_level is not SeniorityLevel.UNKNOWN
    return job.model_copy(
        update={
            "role_level": level.value if known else None,
            "min_years_experience": required_years(plain_posting_text(job.experience_requirement))
            or None,
            "levels_above_candidate": levels_above(candidate_level, level) if comparable else None,
        }
    )
