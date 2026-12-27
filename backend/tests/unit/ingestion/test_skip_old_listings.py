from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.portal_config import PortalEntry, PortalsConfig
from hiresense.ingestion.domain.portal_scanner import PortalScanner, ScanFilters
from hiresense.ingestion.domain.services import IngestionOrchestrator
from hiresense.ingestion.infrastructure import InMemoryJobsRepository
from hiresense.shared.adapters.event_bus.in_memory_bus import InMemoryEventBus
from hiresense.shared.kernel.value_objects import SourceType

LIMIT_DAYS = 90


def _listing(source_id: str, age_days: int | None) -> RawJobListing:
    posted = None if age_days is None else datetime.now(timezone.utc) - timedelta(days=age_days)
    return RawJobListing(source="acme", source_id=source_id, raw_data={"posted": posted})


class _Source:
    def __init__(self, listings: list[RawJobListing]) -> None:
        self.listings = listings

    def source_name(self) -> str:
        return "acme"

    def source_type(self) -> SourceType:
        return SourceType.API

    def supports_snapshot_closure(self) -> bool:
        return True

    async def fetch_jobs(self, *_: Any) -> list[RawJobListing]:
        return self.listings


class _Normalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        return {
            "title": f"Engineer {raw.source_id}",
            "company": "Acme",
            "description": "Build things",
            "skills": [],
            "location": "Remote",
            "url": f"https://example.com/{raw.source_id}",
            "language": "en",
            "posted_date": raw.raw_data["posted"],
        }


def _fetcher(kind: str, source: _Source, repo: InMemoryJobsRepository, limit: int):
    if kind == "boards":
        orchestrator = IngestionOrchestrator(
            sources=[source],
            normalizers={"acme": _Normalizer()},
            event_bus=InMemoryEventBus(),
            repository=repo,
            cooldown_seconds=0,
            closure_miss_threshold=1,
            max_job_age_days=limit,
        )
        return orchestrator.run
    scanner = PortalScanner(
        config=PortalsConfig(
            portals=[PortalEntry(name="acme", platform="greenhouse", board_id="a", categories=[])]
        ),
        adapters={"greenhouse": source},
        normalizers={"greenhouse": _Normalizer()},
        event_bus=InMemoryEventBus(),
        repository=repo,
        closure_miss_threshold=1,
        max_job_age_days=limit,
    )
    return lambda: scanner.scan(ScanFilters())


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["boards", "portals"])
async def test_listings_over_the_age_limit_are_not_saved(kind: str) -> None:
    repo = InMemoryJobsRepository()
    source = _Source([_listing("recent", 5), _listing("old", 320), _listing("undated", None)])

    await _fetcher(kind, source, repo, LIMIT_DAYS)()

    assert {job.source_id for job in repo.list_all()} == {"recent", "undated"}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["boards", "portals"])
async def test_a_limit_of_zero_saves_everything(kind: str) -> None:
    repo = InMemoryJobsRepository()

    await _fetcher(kind, _Source([_listing("old", 320)]), repo, 0)()

    assert len(repo.list_all()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["boards", "portals"])
async def test_a_saved_job_that_ages_past_the_limit_is_not_marked_closed(kind: str) -> None:
    repo = InMemoryJobsRepository()
    source = _Source([_listing("aging", LIMIT_DAYS + 1), _listing("removed", 5)])
    await _fetcher(kind, source, repo, 0)()

    source.listings = source.listings[:1]
    await _fetcher(kind, source, repo, LIMIT_DAYS)()

    statuses = {job.source_id: job.status for job in repo.list_all()}
    assert statuses == {"aging": "open", "removed": "closed"}
