from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from hiresense.ingestion.domain.can_apply_from import can_apply_from
from hiresense.ingestion.domain.job_signals import read_job_signals
from hiresense.ingestion.domain.job_sort import sort_jobs
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.opportunity import (
    InternationalPathway,
    OpportunityType,
)
from hiresense.ingestion.domain.prior_application import PriorApplication
from hiresense.ingestion.domain.seniority import (
    SeniorityLevel,
    extract_min_years,
)
from hiresense.shared.kernel import as_utc


class JobQueryParams(BaseModel):
    page: int = 1
    page_size: int = 20
    source: str | None = None
    company: str | None = None
    keyword: str | None = None
    location: str | None = None
    skills: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    user_location: str | None = None
    strict_location: bool = False
    sort: str | None = None
    # Hide jobs whose match_score is below this threshold (0.0–1.0). When
    # None, no filter is applied. Jobs with match_score == None (not yet
    # scored, e.g. no profile) are passed through because there is no score
    # against which to apply a profile-dependent threshold.
    min_score: float | None = None
    # Floor for jobs that only have a rough score (no LLM score yet). None means
    # they are held to ``min_score`` like the rest.
    rough_min_score: float | None = None
    # Seniority filter. When set, only jobs whose detected seniority is in
    # this set are returned. UNKNOWN passes through unless explicitly excluded.
    seniority_levels: list[SeniorityLevel] | None = None
    # When False (default), jobs with status == "closed" are hidden. Set True
    # to surface them (e.g. the frontend "Show closed" toggle).
    include_closed: bool = False
    # When False (default), jobs flagged quality != "ok" (low_quality / spam)
    # are hidden. Set True to surface them (the "Show low-quality" toggle).
    include_low_quality: bool = False
    # Maximum minimum-years-experience the user is willing to consider.
    # Jobs with no extractable years string pass through.
    max_years_experience: int | None = None
    # Hide jobs whose posted_date is older than this many days (stale / re-
    # surfaced postings). None or <= 0 disables the filter. Jobs with no
    # posted_date are never hidden (unknown age).
    max_age_days: int | None = None
    # Derived opportunity lens. These filters intentionally run in Python
    # because they combine source fields and conservative title detection.
    opportunity_type: OpportunityType | None = None
    international_pathway: InternationalPathway | None = None


class PaginatedResult(BaseModel):
    jobs: list[NormalizedJob]
    total: int
    page: int
    page_size: int
    total_pages: int
    # Per-job count of imported LinkedIn connections at the job's company
    # (normalized match). Only jobs with at least one connection appear.
    connections_by_job: dict[str, int] = {}
    # The candidate's latest application to the job's company (normalized match).
    # Only jobs at a company already applied to appear.
    prior_applications_by_job: dict[str, PriorApplication] = {}


def meets_min_score(job: NormalizedJob, params: JobQueryParams) -> bool:
    """Whether a job clears the score floor that applies to its kind of score.

    A job with no score passes: there is nothing profile-dependent to compare.
    """
    floor = params.min_score
    if job.llm_score is None and params.rough_min_score is not None:
        floor = params.rough_min_score
    return floor is None or job.match_score is None or job.match_score >= floor


def filter_and_paginate(
    jobs: list[NormalizedJob],
    params: JobQueryParams,
) -> PaginatedResult:
    filtered = jobs

    if not params.include_closed:
        filtered = [j for j in filtered if j.status != "closed"]

    if not params.include_low_quality:
        filtered = [j for j in filtered if (j.quality or "ok") == "ok"]

    if params.source:
        filtered = [j for j in filtered if j.source == params.source]

    if params.company:
        target = params.company.strip().lower()
        filtered = [j for j in filtered if j.company.strip().lower() == target]

    if params.keyword:
        kw = params.keyword.lower()
        filtered = [j for j in filtered if kw in j.title.lower() or kw in j.description.lower()]

    if params.location:
        loc = params.location.lower()
        filtered = [j for j in filtered if loc in j.location.lower()]

    if params.skills:
        skill_set = {s.strip().lower() for s in params.skills.split(",") if s.strip()}
        filtered = [j for j in filtered if skill_set & {s.lower() for s in j.skills}]

    # Both sides are normalised: query params arrive naive, stored posted_date
    # is aware, and comparing them raises TypeError (a 500 on the Date From
    # filter). Jobs with no posted_date stay excluded, as before.
    if params.date_from:
        date_from = as_utc(params.date_from)
        filtered = [
            j
            for j in filtered
            if date_from is not None and (p := as_utc(j.posted_date)) is not None and p >= date_from
        ]

    if params.date_to:
        date_to = as_utc(params.date_to)
        filtered = [
            j
            for j in filtered
            if date_to is not None and (p := as_utc(j.posted_date)) is not None and p <= date_to
        ]

    if params.min_score is not None:
        # Apply the floor to every persisted score. The old semantic-score
        # exemption allowed clearly irrelevant jobs to leak into the default
        # list indefinitely, especially after a score-only sort or restart.
        # Jobs with no score still pass so a profile can be added later.
        filtered = [j for j in filtered if meets_min_score(j, params)]

    if params.seniority_levels:
        allowed = set(params.seniority_levels)
        filtered = [j for j in filtered if read_job_signals(j).level in allowed]

    if params.max_years_experience is not None:
        cap = params.max_years_experience
        filtered = [
            j for j in filtered if (extract_min_years(j.experience_requirement) or 0) <= cap
        ]

    if params.opportunity_type:
        filtered = [j for j in filtered if j.opportunity_type == params.opportunity_type.value]

    if params.international_pathway:
        filtered = [
            j for j in filtered if params.international_pathway.value in j.international_pathways
        ]

    if params.max_age_days is not None and params.max_age_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=params.max_age_days)

        def _fresh_enough(job: NormalizedJob) -> bool:
            posted = job.posted_date
            if posted is None:
                return True  # unknown age — never hide
            # Normalise naive datetimes (some sources) to UTC before comparing.
            if posted.tzinfo is None:
                posted = posted.replace(tzinfo=timezone.utc)
            return posted >= cutoff

        filtered = [j for j in filtered if _fresh_enough(j)]

    if params.strict_location and params.user_location:
        home = params.user_location
        filtered = [j for j in filtered if can_apply_from(j, home)]

    filtered = sort_jobs(filtered, params.sort)

    total = len(filtered)
    total_pages = math.ceil(total / params.page_size) if total > 0 else 0
    start = (params.page - 1) * params.page_size
    end = start + params.page_size
    page_jobs = filtered[start:end]

    return PaginatedResult(
        jobs=page_jobs,
        total=total,
        page=params.page,
        page_size=params.page_size,
        total_pages=total_pages,
    )
