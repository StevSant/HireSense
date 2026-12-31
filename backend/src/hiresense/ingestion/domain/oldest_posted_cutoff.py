from __future__ import annotations

from datetime import datetime, timedelta, timezone


def oldest_posted_cutoff(max_age_days: int) -> datetime | None:
    """The earliest acceptable posted date, or None when the limit is off (<= 0)."""
    if max_age_days <= 0:
        return None
    return datetime.now(timezone.utc) - timedelta(days=max_age_days)
