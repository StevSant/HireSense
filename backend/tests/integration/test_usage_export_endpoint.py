from datetime import datetime, timedelta, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hiresense.admin.api import get_usage_aggregator, require_admin, router
from hiresense.admin.domain import UsageAggregator
from hiresense.admin.infrastructure import LLMUsageLogRepository
from hiresense.admin.infrastructure.llm_usage_log_model import LLMUsageLog
from hiresense.shared.infrastructure.database import Base


def _client(aggregator: UsageAggregator) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[require_admin] = lambda: None
    app.dependency_overrides[get_usage_aggregator] = lambda: aggregator
    return TestClient(app)


def _repo_with_rows(ages_in_days: list[int]) -> LLMUsageLogRepository:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory() as s:
        s.add_all(
            [
                LLMUsageLog(
                    feature_key="match_quick_scorer",
                    provider="anthropic",
                    model="claude-haiku-4-5",
                    input_tokens=i,
                    output_tokens=0,
                    total_tokens=i,
                    cost_usd=0.0,
                    latency_ms=1.0,
                    success=True,
                    created_at=now - timedelta(days=age, minutes=i),
                )
                for i, age in enumerate(ages_in_days)
            ]
        )
        s.commit()
    return LLMUsageLogRepository(session_factory=factory)


def test_export_streams_every_row_in_the_window_across_batches():
    repo = _repo_with_rows([0] * 7)
    agg = UsageAggregator(repo=repo, recent_limit=100, export_batch_size=3)

    resp = _client(agg).get("/admin/usage/export")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    lines = resp.text.splitlines()
    assert lines[0].startswith("created_at,")
    assert len(lines) == 1 + 7


def test_export_without_days_uses_the_configured_default_window():
    # Two rows inside the 10-day default window, one far outside it.
    repo = _repo_with_rows([1, 2, 200])
    agg = UsageAggregator(repo=repo, recent_limit=100, export_default_days=10)

    lines = _client(agg).get("/admin/usage/export").text.splitlines()

    assert len(lines) == 1 + 2


def test_export_explicit_days_widens_the_window():
    repo = _repo_with_rows([1, 2, 200])
    agg = UsageAggregator(repo=repo, recent_limit=100, export_default_days=10)

    lines = _client(agg).get("/admin/usage/export?days=365").text.splitlines()

    assert len(lines) == 1 + 3


def test_export_rejects_out_of_range_days():
    agg = UsageAggregator(repo=_repo_with_rows([]), recent_limit=100)

    assert _client(agg).get("/admin/usage/export?days=0").status_code == 422
    assert _client(agg).get("/admin/usage/export?days=366").status_code == 422
