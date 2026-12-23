from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterable, Iterator

from hiresense.admin.domain.csv_formula_guard import neutralize_csv_formula
from hiresense.admin.domain.usage_record import UsageRecord

logger = logging.getLogger(__name__)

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

    By the time a later batch fails, the 200 and headers are already sent, so
    the client only sees a truncated file. The failure is logged here with how
    far the export got, then re-raised so the server aborts the stream rather
    than ending it as if it were complete.
    """
    yield _render([_HEADER])
    rows_written = 0
    try:
        for batch in batches:
            if batch:
                yield _render([_to_row(r) for r in batch])
                rows_written += len(batch)
    except Exception:
        logger.exception(
            "Usage CSV export failed mid-stream after %d rows; the client got a truncated file",
            rows_written,
        )
        raise


def _to_row(r: UsageRecord) -> tuple[object, ...]:
    # Free-text columns go through the formula guard; numeric columns do not,
    # so values such as a negative cost stay numbers in a spreadsheet.
    return (
        r.created_at.isoformat() if r.created_at else "",
        neutralize_csv_formula(r.feature_key),
        neutralize_csv_formula(r.provider),
        neutralize_csv_formula(r.model),
        r.input_tokens,
        r.output_tokens,
        r.total_tokens,
        f"{r.cost_usd:.6f}",
        f"{r.latency_ms:.2f}",
        r.success,
        neutralize_csv_formula(r.error or ""),
    )


def _render(rows: Iterable[Iterable[object]]) -> str:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return buf.getvalue()
