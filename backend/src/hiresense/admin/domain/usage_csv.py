from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator

from hiresense.admin.domain.usage_record import UsageRecord

_HEADER = (
    "created_at",
    "feature_key",
    "provider",
    "model",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "cost_usd",
    "latency_ms",
    "success",
    "error",
)


def iter_usage_csv(batches: Iterable[list[UsageRecord]]) -> Iterator[str]:
    """Render usage records as CSV text, one chunk per batch.

    Yields the header first, then one string per non-empty batch, so a
    streaming response never holds more than a single batch of rows in memory.
    """
    yield _render([_HEADER])
    for batch in batches:
        if batch:
            yield _render([_to_row(r) for r in batch])


def _to_row(r: UsageRecord) -> tuple[object, ...]:
    return (
        r.created_at.isoformat() if r.created_at else "",
        r.feature_key,
        r.provider,
        r.model,
        r.input_tokens,
        r.output_tokens,
        r.total_tokens,
        f"{r.cost_usd:.6f}",
        f"{r.latency_ms:.2f}",
        r.success,
        r.error or "",
    )


def _render(rows: Iterable[Iterable[object]]) -> str:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()
