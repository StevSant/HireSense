from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from hiresense.admin.domain import UsageBucket, UsageRecord, UsageTotals


class LLMUsageLogRepositoryPort(Protocol):
    """Persistence and aggregation for LLM usage records."""

    def insert(
        self,
        *,
        feature_key: str,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        total_tokens: int,
        cost_usd: float,
        latency_ms: float,
        success: bool,
        error: str | None,
        user_id: str | None,
    ) -> None: ...

    def totals(self, since: datetime | None = None) -> UsageTotals: ...

    def timeseries_daily(self, since: datetime) -> list[UsageBucket]: ...

    def breakdown(self, dimension: str, since: datetime | None = None) -> list[UsageBucket]: ...

    def list_recent(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[UsageRecord]: ...

    def list_after(
        self,
        *,
        limit: int,
        after: tuple[datetime, uuid.UUID] | None = None,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        since: datetime | None = None,
    ) -> list[UsageRecord]:
        """One keyset page, newest-first, strictly past the ``(created_at, id)`` cursor.

        The CSV export walks the log with this in bounded batches rather than
        materialising the whole result set.
        """
        ...

    def count_recent(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        feature_key: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> int: ...
