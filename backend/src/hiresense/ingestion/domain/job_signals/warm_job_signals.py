from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from hiresense.ingestion.domain.job_signals.read_job_signals import read_job_signals
from hiresense.ingestion.domain.models import NormalizedJob

logger = logging.getLogger(__name__)


def warm_job_signals(*job_lists: Callable[[], Iterable[NormalizedJob]]) -> None:
    """Read every saved posting once, so the first job list opened need not.

    Best effort: a failure only means that first list is slow.
    """
    try:
        for list_jobs in job_lists:
            for job in list_jobs():
                read_job_signals(job)
    except Exception:
        logger.exception("Could not read saved postings ahead of time")
