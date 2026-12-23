import csv
import io
import logging
from datetime import datetime, timezone

import pytest

from hiresense.admin.domain import UsageRecord, iter_usage_csv


def _record(**overrides) -> UsageRecord:
    fields = {
        "feature_key": "match",
        "provider": "anthropic",
        "model": "m",
        "input_tokens": 1,
        "output_tokens": 2,
        "total_tokens": 3,
        "cost_usd": 0.5,
        "latency_ms": 10.0,
        "success": True,
        "error": None,
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }
    fields.update(overrides)
    return UsageRecord(**fields)


def _rows(chunks) -> list[list[str]]:
    return list(csv.reader(io.StringIO("".join(chunks))))


def test_free_text_columns_are_neutralized():
    record = _record(
        feature_key="=HYPERLINK(1)",
        provider="+prov",
        model="@model",
        error="-2+3 upstream said",
    )

    row = _rows(iter_usage_csv([[record]]))[1]

    assert row[1] == "'=HYPERLINK(1)"
    assert row[2] == "'+prov"
    assert row[3] == "'@model"
    assert row[10] == "'-2+3 upstream said"


def test_numeric_columns_keep_negative_values_untouched():
    record = _record(input_tokens=-5, output_tokens=-1, total_tokens=-6, cost_usd=-0.25)

    row = _rows(iter_usage_csv([[record]]))[1]

    assert row[4:9] == ["-5", "-1", "-6", "-0.250000", "10.00"]


def test_mid_stream_failure_is_logged_with_context_and_reraised(caplog):
    def batches():
        yield [_record(), _record()]
        raise RuntimeError("db went away")

    chunks = iter_usage_csv(batches())
    next(chunks)  # header
    next(chunks)  # first batch

    with caplog.at_level(logging.ERROR), pytest.raises(RuntimeError, match="db went away"):
        next(chunks)

    [entry] = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert "after 2 rows" in entry.getMessage()
    assert entry.exc_info is not None
