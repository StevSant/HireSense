from __future__ import annotations

from typing import Any

import pytest

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.portal_config import PortalEntry, PortalsConfig
from hiresense.ingestion.domain.portal_scanner import (
    PortalScanner,
    ScanFilters,
)
from hiresense.ingestion.infrastructure import InMemoryJobsRepository
from hiresense.shared.kernel.events import DomainEvent

# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeAdapter:
    def __init__(
        self, jobs: list[RawJobListing] | None = None, *, raise_on_fetch: bool = False
    ) -> None:
        self._jobs = jobs or []
        self._raise_on_fetch = raise_on_fetch
        self.calls: list[tuple[str, str]] = []

    def supports_snapshot_closure(self) -> bool:
        return True

    async def fetch_jobs(self, board_id: str, company_name: str) -> list[RawJobListing]:
        self.calls.append((board_id, company_name))
        if self._raise_on_fetch:
            raise RuntimeError("network error")
        return self._jobs


class FakeNormalizer:
    def __init__(
        self, title: str = "Engineer", company: str = "Acme", url: str = "https://example.com/1"
    ) -> None:
        self._title = title
        self._company = company
        self._url = url

    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        return {
            "title": raw.raw_data.get("title", self._title),
            "company": raw.raw_data.get("company", self._company),
            "description": "Some description",
            "skills": [],
            "location": "Remote",
            "salary_range": None,
            "url": raw.raw_data.get("url", self._url),
            "language": "en",
            "posted_date": None,
        }


class FakeEventBus:
    def __init__(self) -> None:
        self.published: list[DomainEvent] = []

    async def publish(self, event: DomainEvent) -> None:
        self.published.append(event)


def _make_raw(
    title: str = "Engineer", company: str = "Acme", url: str = "https://example.com/1"
) -> RawJobListing:
    return RawJobListing(
        source="test",
        source_id="1",
        raw_data={"title": title, "company": company, "url": url},
    )


def _make_config(*portals: PortalEntry) -> PortalsConfig:
    return PortalsConfig(portals=list(portals))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_scan_all_portals() -> None:
    """Two portals on different platforms — both get scanned and results merged."""
    raw_gh = _make_raw("Backend Dev", "GreenCo", "https://gh.example.com/1")
    raw_lv = _make_raw("Frontend Dev", "LeverCo", "https://lv.example.com/1")

    adapter_gh = FakeAdapter([raw_gh])
    adapter_lv = FakeAdapter([raw_lv])

    config = _make_config(
        PortalEntry(
            name="GreenCo", platform="greenhouse", board_id="greenco", categories=["engineering"]
        ),
        PortalEntry(
            name="LeverCo", platform="lever", board_id="leverco", categories=["engineering"]
        ),
    )
    adapters = {"greenhouse": adapter_gh, "lever": adapter_lv}
    normalizers = {"greenhouse": FakeNormalizer(), "lever": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.total_fetched == 2
    assert result.new == 2
    assert result.duplicates == 0
    assert len(result.jobs) == 2
    assert result.errors == []
    assert len(adapter_gh.calls) == 1
    assert len(adapter_lv.calls) == 1


@pytest.mark.asyncio
async def test_scan_filters_by_category() -> None:
    """Only portals whose categories overlap with the filter are scanned."""
    raw = _make_raw()
    adapter_eng = FakeAdapter([raw])
    adapter_design = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(
            name="EngCo", platform="greenhouse", board_id="engco", categories=["engineering"]
        ),
        PortalEntry(name="DesignCo", platform="lever", board_id="designco", categories=["design"]),
    )
    adapters = {"greenhouse": adapter_eng, "lever": adapter_design}
    normalizers = {"greenhouse": FakeNormalizer(), "lever": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters(categories=["engineering"]))

    assert result.new == 1
    assert len(adapter_eng.calls) == 1
    assert len(adapter_design.calls) == 0


@pytest.mark.asyncio
async def test_scan_filters_by_company() -> None:
    """Only portals whose name matches a company in the filter are scanned."""
    raw = _make_raw()
    adapter_a = FakeAdapter([raw])
    adapter_b = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(name="CompanyA", platform="greenhouse", board_id="ca", categories=[]),
        PortalEntry(name="CompanyB", platform="lever", board_id="cb", categories=[]),
    )
    adapters = {"greenhouse": adapter_a, "lever": adapter_b}
    normalizers = {"greenhouse": FakeNormalizer(), "lever": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters(companies=["CompanyA"]))

    assert result.new == 1
    assert len(adapter_a.calls) == 1
    assert len(adapter_b.calls) == 0


@pytest.mark.asyncio
async def test_scan_deduplicates() -> None:
    """The same raw job returned twice yields new=1, duplicates=1."""
    raw = _make_raw("Engineer", "Acme", "https://example.com/1")
    adapter = FakeAdapter([raw, raw])

    config = _make_config(
        PortalEntry(name="Acme", platform="greenhouse", board_id="acme", categories=[]),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer("Engineer", "Acme", "https://example.com/1")}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.total_fetched == 2
    assert result.new == 1
    assert result.duplicates == 1
    assert len(result.jobs) == 1


@pytest.mark.asyncio
async def test_scan_collects_errors() -> None:
    """When an adapter raises, the error is collected and scanning continues."""
    raw = _make_raw()
    adapter_ok = FakeAdapter([raw])
    adapter_bad = FakeAdapter(raise_on_fetch=True)

    config = _make_config(
        PortalEntry(name="GoodCo", platform="greenhouse", board_id="good", categories=[]),
        PortalEntry(name="BadCo", platform="lever", board_id="bad", categories=[]),
    )
    adapters = {"greenhouse": adapter_ok, "lever": adapter_bad}
    normalizers = {"greenhouse": FakeNormalizer(), "lever": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.new == 1
    assert len(result.errors) == 1
    assert result.errors[0].portal == "BadCo"
    assert result.errors[0].platform == "lever"
    assert "network error" in result.errors[0].error


@pytest.mark.asyncio
async def test_scan_publishes_event_when_jobs_found() -> None:
    """A JobsIngestedEvent is published when at least one new job is found."""
    raw = _make_raw()
    adapter = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(name="SomeCo", platform="greenhouse", board_id="someco", categories=[]),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.new == 1
    assert len(bus.published) == 1
    event = bus.published[0]
    assert event.event_type == "jobs.ingested"
    assert event.source == "portal_scan"
    assert len(event.job_ids) == 1


@pytest.mark.asyncio
async def test_scan_no_event_when_no_new_jobs() -> None:
    """No event is published when no jobs are found."""
    adapter = FakeAdapter([])  # returns nothing

    config = _make_config(
        PortalEntry(name="EmptyCo", platform="greenhouse", board_id="empty", categories=[]),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.new == 0
    assert bus.published == []


@pytest.mark.asyncio
async def test_scan_filters_by_keyword() -> None:
    """Only jobs whose title or description match the keyword are included."""
    raw_match = _make_raw("Backend Engineer", "Acme", "https://example.com/1")
    raw_no_match = _make_raw("Designer", "Acme", "https://example.com/2")
    adapter = FakeAdapter([raw_match, raw_no_match])

    config = _make_config(
        PortalEntry(name="Acme", platform="greenhouse", board_id="acme", categories=[]),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters(keyword="engineer"))

    assert result.total_fetched == 2
    assert result.new == 1
    assert result.jobs[0].title == "Backend Engineer"


@pytest.mark.asyncio
async def test_scan_stores_jobs_internally() -> None:
    """After scanning, jobs are accessible via list_jobs()."""
    raw = _make_raw("Engineer", "Acme", "https://example.com/1")
    adapter = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(
            name="Acme", platform="greenhouse", board_id="acme", categories=["engineering"]
        ),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    assert scanner.list_jobs() == []

    await scanner.scan(ScanFilters())
    stored = scanner.list_jobs()
    assert len(stored) == 1
    assert stored[0].title == "Engineer"


@pytest.mark.asyncio
async def test_scan_sets_platform_and_categories() -> None:
    """Scanned jobs get platform and categories from the portal config."""
    raw = _make_raw("Engineer", "Acme", "https://example.com/1")
    adapter = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(
            name="Acme", platform="greenhouse", board_id="acme", categories=["ai-research"]
        ),
    )
    adapters = {"greenhouse": adapter}
    normalizers = {"greenhouse": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.jobs[0].source == "Acme"
    assert result.jobs[0].platform == "greenhouse"
    assert result.jobs[0].categories == ["ai-research"]


@pytest.mark.asyncio
async def test_scan_skips_disabled_portals() -> None:
    """Disabled portals are not scanned."""
    raw = _make_raw()
    adapter_enabled = FakeAdapter([raw])
    adapter_disabled = FakeAdapter([raw])

    config = _make_config(
        PortalEntry(
            name="EnabledCo", platform="greenhouse", board_id="enabled", categories=[], enabled=True
        ),
        PortalEntry(
            name="DisabledCo", platform="lever", board_id="disabled", categories=[], enabled=False
        ),
    )
    adapters = {"greenhouse": adapter_enabled, "lever": adapter_disabled}
    normalizers = {"greenhouse": FakeNormalizer(), "lever": FakeNormalizer()}
    bus = FakeEventBus()

    scanner = PortalScanner(
        config=config,
        adapters=adapters,
        normalizers=normalizers,
        event_bus=bus,
        repository=InMemoryJobsRepository(),
    )
    result = await scanner.scan(ScanFilters())

    assert result.new == 1
    assert len(adapter_enabled.calls) == 1
    assert len(adapter_disabled.calls) == 0


# ---------------------------------------------------------------------------
# Lifecycle: disappearance closure for snapshot portals (Task 12)
# ---------------------------------------------------------------------------


class ScriptedAdapter:
    """Returns a pre-scripted batch of RawJobListing per successive scan."""

    def __init__(self, batches: list[list[RawJobListing]]) -> None:
        self._batches = batches
        self._i = 0
        self.calls: list[tuple[str, str]] = []

    def supports_snapshot_closure(self) -> bool:
        return True

    async def fetch_jobs(self, board_id: str, company_name: str) -> list[RawJobListing]:
        self.calls.append((board_id, company_name))
        batch = self._batches[min(self._i, len(self._batches) - 1)]
        self._i += 1
        return batch


class FakeIndexer:
    def __init__(self) -> None:
        self.indexed: list[list[str]] = []
        self.removed: list[list[str]] = []

    async def index(self, jobs) -> int:
        self.indexed.append([j.id for j in jobs])
        return len(jobs)

    async def remove(self, job_ids) -> None:
        self.removed.append(list(job_ids))


def _portal_raw(sid: str) -> RawJobListing:
    return RawJobListing(
        source="Acme",
        source_id=sid,
        raw_data={"title": "Engineer", "company": "Acme", "url": f"https://acme.example.com/{sid}"},
    )


@pytest.mark.asyncio
async def test_scan_closes_portal_job_missing_after_threshold() -> None:
    adapter = ScriptedAdapter(
        [[_portal_raw("1"), _portal_raw("2")], [_portal_raw("1")], [_portal_raw("1")]]
    )
    config = _make_config(
        PortalEntry(name="Acme", platform="greenhouse", board_id="acme", categories=[]),
    )
    indexer = FakeIndexer()
    repo = InMemoryJobsRepository()
    scanner = PortalScanner(
        config=config,
        adapters={"greenhouse": adapter},
        normalizers={"greenhouse": FakeNormalizer()},
        event_bus=FakeEventBus(),
        repository=repo,
        indexer=indexer,
    )  # default threshold 2

    await scanner.scan(ScanFilters())  # scan 1: jobs 1 & 2 open
    gone_id = next(j.id for j in repo.list_all() if j.source_id == "2")

    await scanner.scan(ScanFilters())  # scan 2: job 2 missed -> 1
    assert repo.get_by_id(gone_id).status == "open"

    await scanner.scan(ScanFilters())  # scan 3: job 2 missed -> 2 -> closed
    assert repo.get_by_id(gone_id).status == "closed"
    assert indexer.removed[-1] == [gone_id]


@pytest.mark.asyncio
async def test_scan_skips_a_malformed_posting_and_keeps_the_rest() -> None:
    """One posting the job model rejects must not abort the scan."""

    class BadDateNormalizer(FakeNormalizer):
        def normalize(self, raw: RawJobListing) -> dict[str, Any]:
            data = super().normalize(raw)
            return {**data, "posted_date": raw.raw_data.get("date")}

    good = _make_raw(url="https://example.com/good")
    bad = RawJobListing(
        source="test",
        source_id="2",
        raw_data={"title": "Broken", "url": "https://example.com/bad", "date": "not a date"},
    )
    adapter = FakeAdapter([bad, good])
    repository = InMemoryJobsRepository()
    scanner = PortalScanner(
        config=PortalsConfig(
            portals=[PortalEntry(name="Acme", platform="greenhouse", board_id="a", categories=[])]
        ),
        adapters={"greenhouse": adapter},
        normalizers={"greenhouse": BadDateNormalizer()},
        event_bus=FakeEventBus(),
        repository=repository,
    )

    result = await scanner.scan(ScanFilters())

    assert [job.url for job in result.jobs] == ["https://example.com/good"]
    assert [(e.portal, e.platform) for e in result.errors] == [("Acme", "greenhouse")]
    assert "1 of 2" in result.errors[0].error


@pytest.mark.asyncio
async def test_a_malformed_posting_is_not_closed_but_a_removed_one_is() -> None:
    class BadDateNormalizer(FakeNormalizer):
        def normalize(self, raw: RawJobListing) -> dict[str, Any]:
            return {**super().normalize(raw), "posted_date": raw.raw_data.get("date")}

    def posting(source_id: str, date: str | None = None) -> RawJobListing:
        return RawJobListing(
            source="test",
            source_id=source_id,
            raw_data={"url": f"https://example.com/{source_id}", "date": date},
        )

    adapter = FakeAdapter([posting("kept"), posting("removed"), posting("broken")])
    repository = InMemoryJobsRepository()
    scanner = PortalScanner(
        config=_make_config(
            PortalEntry(name="Acme", platform="greenhouse", board_id="a", categories=[])
        ),
        adapters={"greenhouse": adapter},
        normalizers={"greenhouse": BadDateNormalizer()},
        event_bus=FakeEventBus(),
        repository=repository,
        closure_miss_threshold=1,
    )
    first = await scanner.scan(ScanFilters())

    adapter._jobs = [posting("kept"), posting("broken", date="not a date")]
    await scanner.scan(ScanFilters())

    status = {job.source_id: repository.get_by_id(job.id).status for job in first.jobs}
    assert status == {"kept": "open", "removed": "closed", "broken": "open"}
