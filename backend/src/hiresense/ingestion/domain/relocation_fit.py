from __future__ import annotations

from hiresense.ingestion.domain.annual_usd_salary import annual_usd_salary
from hiresense.ingestion.domain.level_gap import level_gap
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import InternationalPathway
from hiresense.ingestion.domain.seniority import SeniorityLevel

# Stated sponsorship outweighs everything else combined: a well-paid, well-matched
# role is no use for moving if nobody has said they will file the paperwork.
_SPONSORS = 1.0
_PAST_SPONSOR = 0.3
_VISA_NOT_REQUIRED = 0.4
_INTERNSHIP = 0.2
_SALARY = 0.15
_MATCH = 0.3
# Two levels up is out of reach, so it drops below every reachable sponsor.
_OUT_OF_REACH = -1.0
_OUT_OF_REACH_GAP = 2
# One level up is worth trying, after the roles that ask for no more than you have.
_STRETCH = -0.25


def with_relocation_fit(
    job: NormalizedJob,
    salary_target_usd: int,
    candidate_level: SeniorityLevel = SeniorityLevel.UNKNOWN,
) -> NormalizedJob:
    """Score how promising a posting is for moving to the US, with its reasons."""
    routes = job.international_pathways
    score = _MATCH * (job.match_score or 0.0)
    reasons: list[str] = []
    if InternationalPathway.US_VISA_SPONSORSHIP in routes:
        score += _SPONSORS
        reasons.append("Posting mentions visa sponsorship")
    if InternationalPathway.US_PAST_SPONSOR in routes:
        score += _PAST_SPONSOR
        reasons.append(f"{job.employer_h1b_approvals} new H-1B approvals on record")
    if InternationalPathway.US_VISA_NOT_REQUIRED in routes:
        score += _VISA_NOT_REQUIRED
        reasons.append("Says no US visa is required: ask about relocating")
    if InternationalPathway.US_INTERNSHIP in routes:
        score += _INTERNSHIP
        reasons.append("US internship: ask if they support a J-1 visa")
    salary = annual_usd_salary(job.salary_range)
    if salary is not None and salary >= salary_target_usd:
        score += _SALARY
        reasons.append(f"Pays up to ${salary:,}")
    gap = level_gap(candidate_level, job.title, job.experience_requirement)
    if gap >= _OUT_OF_REACH_GAP:
        score += _OUT_OF_REACH
        reasons.append("Asks for more experience than you have")
    elif gap:
        score += _STRETCH
        reasons.append("A stretch: one level above yours")
    return job.model_copy(update={"relocation_score": score, "relocation_reasons": reasons})
