from __future__ import annotations

from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.oldest_posted_cutoff import oldest_posted_cutoff
from hiresense.shared.kernel import as_utc


def split_by_posting_age(
    jobs: list[NormalizedJob], max_age_days: int
) -> tuple[list[NormalizedJob], list[NormalizedJob]]:
    """Split listings into (worth saving, too old to save).

    A listing with no posted date is kept: its age is unknown, not old.
    """
    cutoff = oldest_posted_cutoff(max_age_days)
    if cutoff is None:
        return jobs, []
    kept: list[NormalizedJob] = []
    too_old: list[NormalizedJob] = []
    for job in jobs:
        posted = as_utc(job.posted_date)
        (too_old if posted is not None and posted < cutoff else kept).append(job)
    return kept, too_old
