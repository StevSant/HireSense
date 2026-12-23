from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from hiresense.admin.domain.usage_bucket import UsageBucket
from hiresense.admin.domain.usage_csv import iter_usage_csv
from hiresense.admin.domain.usage_record import UsageRecord
from hiresense.admin.domain.usage_totals import UsageTotals
from hiresense.admin.ports import LLMUsageLogRepositoryPort


@dataclass(frozen=True)
class DashboardSummary:
    today: UsageTotals
    this_month: UsageTotals
    all_time: UsageTotals


class UsageAggregator:
    """Read-side service for the admin usage dashboard."""

    def __init__(
        self,
        repo: LLMUsageLogRepositoryPort,
        recent_limit: int,
        export_batch_size: int = 1000,
        export_default_days: int = 90,
    ) -> None:
        if export_batch_size < 1:
            raise ValueError("export_batch_size must be >= 1")
        if export_default_days < 1:
            raise ValueError("export_default_days must be >= 1")
        self._repo = repo
        self._recent_limit = recent_limit
        self._export_batch_size = export_batch_size
        self._export_default_days = export_default_days

    def summary(self) -> DashboardSummary:
        now = datetime.now(timezone.utc)
        start_of_today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_of_month = start_of_today.replace(day=1)
        return DashboardSummary(
            today=self._repo.totals(since=start_of_today),
            this_month=self._repo.totals(since=start_of_month),
            all_time=self._repo.totals(),
        )

    def timeseries(self, days: int = 30) -> list[UsageBucket]:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        return self._repo.timeseries_daily(since=since)

    def breakdown(self, dimension: str, days: int | None = 30) -> list[UsageBucket]:
        since = None if days is None else datetime.now(timezone.utc) - timedelta(days=days)
        return self._repo.breakdown(dimension=dimension, since=since)

    def recent_calls(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        days: int | None = None,
        sort: str | None = None,
    ) -> list[UsageRecord]:
        since = None if days is None else datetime.now(timezone.utc) - timedelta(days=days)
        effective_limit = self._recent_limit if limit is None else limit
        return self._repo.list_recent(
            limit=effective_limit,
            offset=offset,
            provider=provider,
            model=model,
            feature_key=feature_key,
            since=since,
            sort=sort,
        )

    def count_recent_calls(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        days: int | None = None,
    ) -> int:
        """Total rows behind `recent_calls` under the same filters."""
        since = None if days is None else datetime.now(timezone.utc) - timedelta(days=days)
        return self._repo.count_recent(
            provider=provider,
            model=model,
            feature_key=feature_key,
            since=since,
        )

    def export_csv(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        days: int | None = None,
    ) -> Iterator[str]:
        """Stream the usage log as CSV chunks, one keyset batch at a time.

        The log is append-only and unbounded, so the export never loads it
        whole: it is always windowed (``days`` falls back to the configured
        default) and read in ``export_batch_size`` batches.
        """
        window = self._export_default_days if days is None else days
        since = datetime.now(timezone.utc) - timedelta(days=window)
        return iter_usage_csv(
            self._export_batches(
                provider=provider, model=model, feature_key=feature_key, since=since
            )
        )

    def _export_batches(
        self,
        *,
        provider: str | None,
        model: str | None,
        feature_key: str | None,
        since: datetime,
    ) -> Iterator[list[UsageRecord]]:
        after: tuple[datetime, uuid.UUID] | None = None
        while True:
            batch = self._repo.list_after(
                limit=self._export_batch_size,
                after=after,
                provider=provider,
                model=model,
                feature_key=feature_key,
                since=since,
            )
            if not batch:
                return
            yield batch
            if len(batch) < self._export_batch_size:
                return
            last = batch[-1]
            if last.created_at is None or last.id is None:
                return
            after = (last.created_at, last.id)
