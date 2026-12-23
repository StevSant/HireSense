import uuid
from datetime import datetime, timedelta, timezone

import pytest

from hiresense.admin.domain import UsageAggregator, UsageRecord


def _record(i: int) -> UsageRecord:
    return UsageRecord(
        feature_key="f",
        provider="anthropic",
        model="m",
        input_tokens=i,
        output_tokens=0,
        total_tokens=i,
        cost_usd=0.0,
        latency_ms=0.0,
        success=True,
        error=None,
        user_id=None,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc) - timedelta(minutes=i),
        id=uuid.uuid4(),
    )


class _KeysetRepo:
    """Serves `rows` (already newest-first) through the keyset contract."""

    def __init__(self, rows: list[UsageRecord]) -> None:
        self._rows = rows
        self.calls: list[dict] = []

    def list_after(self, *, limit, after, provider, model, feature_key, since):
        self.calls.append({"limit": limit, "after": after, "since": since})
        start = 0
        if after is not None:
            start = next(i for i, r in enumerate(self._rows) if (r.created_at, r.id) == after) + 1
        return self._rows[start : start + limit]


def test_export_reads_in_bounded_batches_and_emits_every_row():
    rows = [_record(i) for i in range(7)]
    repo = _KeysetRepo(rows)
    agg = UsageAggregator(repo=repo, recent_limit=100, export_batch_size=3)

    chunks = list(agg.export_csv())

    # 7 rows in batches of 3 -> 3, 3, 1; the short last batch ends the walk.
    assert [c["limit"] for c in repo.calls] == [3, 3, 3]
    assert repo.calls[0]["after"] is None
    assert repo.calls[1]["after"] == (rows[2].created_at, rows[2].id)
    # Header chunk + one chunk per batch.
    assert len(chunks) == 4
    lines = "".join(chunks).splitlines()
    assert lines[0].startswith("created_at,feature_key")
    assert [int(line.split(",")[4]) for line in lines[1:]] == list(range(7))


def test_export_stops_on_empty_batch_when_total_is_a_multiple_of_batch():
    repo = _KeysetRepo([_record(i) for i in range(4)])
    agg = UsageAggregator(repo=repo, recent_limit=100, export_batch_size=2)

    lines = "".join(agg.export_csv()).splitlines()

    assert len(lines) == 5
    assert len(repo.calls) == 3  # 2, 2, then an empty page terminates


def test_export_is_lazy_until_iterated():
    repo = _KeysetRepo([_record(0)])
    agg = UsageAggregator(repo=repo, recent_limit=100)

    chunks = agg.export_csv()

    assert repo.calls == []
    list(chunks)
    assert len(repo.calls) == 1


def test_export_defaults_to_configured_window_when_days_omitted():
    repo = _KeysetRepo([])
    agg = UsageAggregator(repo=repo, recent_limit=100, export_default_days=30)

    before = datetime.now(timezone.utc)
    list(agg.export_csv())

    since = repo.calls[0]["since"]
    assert since is not None
    assert abs((before - since) - timedelta(days=30)) < timedelta(minutes=1)


def test_export_honours_explicit_days():
    repo = _KeysetRepo([])
    agg = UsageAggregator(repo=repo, recent_limit=100, export_default_days=30)

    before = datetime.now(timezone.utc)
    list(agg.export_csv(days=7))

    assert abs((before - repo.calls[0]["since"]) - timedelta(days=7)) < timedelta(minutes=1)


def test_export_with_no_rows_emits_only_the_header():
    agg = UsageAggregator(repo=_KeysetRepo([]), recent_limit=100)

    lines = "".join(agg.export_csv()).splitlines()

    assert len(lines) == 1


@pytest.mark.parametrize("kwargs", [{"export_batch_size": 0}, {"export_default_days": 0}])
def test_rejects_non_positive_export_settings(kwargs):
    with pytest.raises(ValueError):
        UsageAggregator(repo=_KeysetRepo([]), recent_limit=100, **kwargs)
