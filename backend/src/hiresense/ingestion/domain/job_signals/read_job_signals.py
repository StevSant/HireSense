from __future__ import annotations

from hiresense.ingestion.domain.job_signals.find_skills import find_skills
from hiresense.ingestion.domain.job_signals.job_signals import JobSignals
from hiresense.ingestion.domain.level_gap import role_level
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import OpportunityType
from hiresense.ingestion.domain.posting_text import plain_posting_text
from hiresense.ingestion.domain.seniority import SeniorityLevel

# Reading a posting takes about a millisecond and the feed ranks the whole corpus
# on every request, so results are kept until the text changes. Entries hold a few
# short strings; the oldest are dropped first.
_MAX_ENTRIES = 50_000
_cache: dict[tuple[str, int], JobSignals] = {}


def _level(job: NormalizedJob, text: str) -> SeniorityLevel:
    """The level the board states, else the one the posting implies."""
    if job.stated_level is not None:
        try:
            return SeniorityLevel(job.stated_level)
        except ValueError:
            pass
    if job.opportunity_type == OpportunityType.INTERNSHIP.value:
        return SeniorityLevel.INTERN
    requirement = job.experience_requirement
    if requirement != job.description:
        text = plain_posting_text(requirement)
    return role_level(job.title, text)


def read_job_signals(job: NormalizedJob) -> JobSignals:
    """The level and technologies a posting asks for."""
    stated = (job.stated_level, job.employment_type, job.experience_requirement)
    key = (job.id, hash((job.title, job.company, tuple(job.skills), job.description, *stated)))
    cached = _cache.get(key)
    if cached is not None:
        return cached
    text = plain_posting_text(job.description)
    # "Databricks" on a Databricks posting is the employer, not a requirement.
    employer = find_skills(job.company or "")
    title_skills = find_skills(job.title) - employer
    listed = find_skills("\n".join(job.skills)) if job.skills else frozenset()
    signals = JobSignals(
        level=_level(job, text),
        title_skills=title_skills,
        skills=(find_skills(text) - employer) | title_skills | listed,
    )
    # Single dict operations, so concurrent worker threads can at worst repeat work.
    while len(_cache) >= _MAX_ENTRIES:
        _cache.pop(next(iter(_cache), key), None)
    _cache[key] = signals
    return signals
