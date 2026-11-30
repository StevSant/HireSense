from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.admin.infrastructure import LLMUsageLogRepository
from hiresense.admin.infrastructure.llm_usage_log_model import LLMUsageLog
from hiresense.shared.infrastructure.database import Base


def _factory():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed(factory, n: int):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as s:
        s.add_all(
            [
                LLMUsageLog(
                    feature_key="match_quick_scorer",
                    provider="anthropic",
                    model="claude-haiku-4-5",
                    input_tokens=i,
                    output_tokens=i,
                    total_tokens=2 * i,
                    cost_usd=0.0,
                    latency_ms=1.0,
                    success=True,
                    error=None,
                    user_id=None,
                    # Distinct, increasing timestamps so "newest-first" is well-defined.
                    created_at=base + timedelta(minutes=i),
                )
                for i in range(20)
            ]
        )
        s.commit()


def test_list_recent_applies_limit_and_orders_newest_first():
    factory = _factory()
    _seed(factory, 20)
    repo = LLMUsageLogRepository(session_factory=factory)

    rows = repo.list_recent(limit=5)

    # Only `limit` rows come back even though 20 exist.
    assert len(rows) == 5
    # Newest-first: created_at strictly descending.
    timestamps = [r.created_at for r in rows]
    assert timestamps == sorted(timestamps, reverse=True)
    # The 5 newest were minutes 19..15 (input_tokens carries the index).
    assert [r.input_tokens for r in rows] == [19, 18, 17, 16, 15]


def _seed_with_ties(factory) -> int:
    """12 rows where every timestamp is shared by 3 rows, to exercise the id tie-break."""
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with factory() as s:
        s.add_all(
            [
                LLMUsageLog(
                    feature_key="match_quick_scorer" if i % 2 else "cv_generator",
                    provider="anthropic",
                    model="claude-haiku-4-5",
                    input_tokens=i,
                    output_tokens=0,
                    total_tokens=i,
                    cost_usd=0.0,
                    latency_ms=1.0,
                    success=True,
                    error=None,
                    user_id=None,
                    created_at=base + timedelta(minutes=i // 3),
                )
                for i in range(12)
            ]
        )
        s.commit()
    return 12


def _walk(repo, batch: int, **filters):
    seen, after = [], None
    while True:
        page = repo.list_after(limit=batch, after=after, **filters)
        assert len(page) <= batch
        seen.extend(page)
        if len(page) < batch:
            return seen
        after = (page[-1].created_at, page[-1].id)


def test_list_after_walks_every_row_exactly_once_across_timestamp_ties():
    factory = _factory()
    total = _seed_with_ties(factory)
    repo = LLMUsageLogRepository(session_factory=factory)

    rows = _walk(repo, batch=2)

    assert len(rows) == total
    assert len({r.id for r in rows}) == total
    keys = [(r.created_at, r.id) for r in rows]
    assert keys == sorted(keys, reverse=True)


def test_list_after_applies_filters_and_window():
    factory = _factory()
    _seed_with_ties(factory)
    repo = LLMUsageLogRepository(session_factory=factory)

    since = datetime(2026, 1, 1, 0, 2, tzinfo=timezone.utc)
    rows = _walk(repo, batch=4, feature_key="cv_generator", since=since)

    # Minutes 2..3 hold indices 6..11; even indices are cv_generator -> 6, 8, 10.
    assert sorted(r.input_tokens for r in rows) == [6, 8, 10]
