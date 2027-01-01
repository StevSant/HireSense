from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from hiresense.ingestion.adapters import FreshRemoteRolesAdapter
from hiresense.ingestion.domain.can_apply_from import can_apply_from
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.domain.normalizers import FreshRemoteRolesNormalizer
from hiresense.ingestion.domain.services import IngestionOrchestrator
from hiresense.ingestion.domain.source_capabilities import SOURCE_CAPABILITY_REGISTRY
from hiresense.ingestion.infrastructure import InMemoryJobsRepository
from hiresense.shared.adapters.event_bus.in_memory_bus import InMemoryEventBus
from hiresense.shared.config.groups import IngestionSettings, JobSourcesSettings

FEED_URL = "https://feed.test/jobs.xml"
LINK = "https://freshremoteroles.com/jobs/acme-engineer-1?utm_source=rss&amp;utm_medium=feed"


def _item(
    guid: str = "frr-feed-1",
    *,
    title: str = "Backend Engineer",
    direction: str = "engineering",
    location: str = "United States",
    countries: tuple[str, ...] = ("US",),
    extra: str = "",
) -> str:
    return f"""<item>
      <title>{title} at Acme</title><link>{LINK}</link>
      <guid isPermaLink="false">{guid}</guid>
      <description>Acme · {location} · Full-time</description>
      <frr:title>{title}</frr:title><frr:company>Acme</frr:company>
      <frr:direction>{direction}</frr:direction>
      <frr:published_at>2026-12-31T12:02:45.859Z</frr:published_at>
      <frr:location>{location}</frr:location>
      {"".join(f"<frr:country>{code}</frr:country>" for code in countries)}
      <frr:employment_type code="FULL_TIME">Full-time</frr:employment_type>
      <frr:description>Build APIs.</frr:description>{extra}
    </item>"""


def _salary(low: int, high: int) -> str:
    return (
        f"<frr:salary_range><frr:min>{low}</frr:min><frr:max>{high}</frr:max>"
        "<frr:currency>USD</frr:currency><frr:interval>year</frr:interval></frr:salary_range>"
    )


def _feed(*items: str) -> str:
    return (
        '<rss version="2.0" xmlns:frr="https://freshremoteroles.com/ns/jobs/v1">'
        f"<channel><title>Jobs</title>{''.join(items)}</channel></rss>"
    )


def _adapter(
    body: str, *, directions: tuple[str, ...] = (), status: int = 200
) -> tuple[FreshRemoteRolesAdapter, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, text=body)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return FreshRemoteRolesAdapter(client, FEED_URL, list(directions)), requests


def _as_job(fields: dict) -> NormalizedJob:
    return NormalizedJob(id="1", source="freshremoteroles", source_type="rss", **fields)


@pytest.mark.asyncio
async def test_maps_every_field_from_one_request() -> None:
    extra = (
        '<frr:technology code="node.js">Node</frr:technology>'
        '<frr:technology code="sql">SQL</frr:technology>'
        "<frr:salary>$125,000 - $150,000 a year</frr:salary>" + _salary(125000, 150000)
    )
    adapter, requests = _adapter(_feed(_item(extra=extra)))

    (raw,) = await adapter.fetch_jobs()

    assert [str(request.url) for request in requests] == [FEED_URL]
    assert raw.source == "freshremoteroles" and raw.source_id == "frr-feed-1"
    assert FreshRemoteRolesNormalizer().normalize(raw) == {
        "title": "Backend Engineer",
        "company": "Acme",
        "description": "Build APIs.",
        "skills": ["Node", "SQL"],
        "location": "United States",
        "countries": ["United States"],
        "remote_modality": "remote",
        "employment_type": "full_time",
        "salary_range": "$125,000 - $150,000 a year",
        "source_metadata": {
            "salary_min": 125000.0,
            "salary_max": 150000.0,
            "salary_currency": "USD",
            "salary_period": "year",
        },
        "url": LINK.replace("&amp;", "&"),
        "language": "en",
        "posted_date": datetime(2026, 12, 31, 12, 2, 45, 859000, tzinfo=timezone.utc),
    }


@pytest.mark.asyncio
async def test_salary_ranges_per_location_are_not_reduced_to_one() -> None:
    extra = "<frr:salary>$110,000 - $150,000 a year</frr:salary>"
    extra += _salary(125000, 150000) + _salary(110000, 130000)
    adapter, _ = _adapter(_feed(_item(extra=extra)))

    (raw,) = await adapter.fetch_jobs()
    job = FreshRemoteRolesNormalizer().normalize(raw)

    assert job["salary_range"] == "$110,000 - $150,000 a year"
    assert job["source_metadata"] == {}


@pytest.mark.parametrize(
    ("location", "countries", "expected"),
    [
        ("Latin America", ("AR", "BR", "EC"), True),
        ("Worldwide", (), True),
        ("Germany", ("DE",), False),
    ],
)
@pytest.mark.asyncio
async def test_country_codes_work_with_the_can_apply_check(
    location: str, countries: tuple[str, ...], expected: bool
) -> None:
    adapter, _ = _adapter(_feed(_item(location=location, countries=countries)))

    (raw,) = await adapter.fetch_jobs()
    job = _as_job(FreshRemoteRolesNormalizer().normalize(raw))

    assert can_apply_from(job, "Ecuador") is expected


@pytest.mark.parametrize(
    ("directions", "expected"),
    [(("engineering",), ["a"]), ((), ["a", "b"])],
)
@pytest.mark.asyncio
async def test_directions_narrow_the_feed_and_empty_keeps_all(
    directions: tuple[str, ...], expected: list[str]
) -> None:
    feed = _feed(_item("a"), _item("b", direction="healthcare"))
    adapter, _ = _adapter(feed, directions=directions)

    assert [raw.source_id for raw in await adapter.fetch_jobs()] == expected


@pytest.mark.asyncio
async def test_skips_items_without_identity_and_repeats() -> None:
    adapter, _ = _adapter(_feed(_item("a"), _item("a"), _item(""), _item("b", title="")))

    assert [raw.source_id for raw in await adapter.fetch_jobs()] == ["a"]


@pytest.mark.asyncio
async def test_fetching_the_same_item_twice_keeps_one_job() -> None:
    adapter, _ = _adapter(_feed(_item()))
    repository = InMemoryJobsRepository()
    orchestrator = IngestionOrchestrator(
        sources=[adapter],
        normalizers={"freshremoteroles": FreshRemoteRolesNormalizer()},
        event_bus=InMemoryEventBus(),
        repository=repository,
        cooldown_seconds=0,
    )

    await orchestrator.run()
    await orchestrator.run()

    (job,) = repository.list_all()
    assert job.source_id == "frr-feed-1"
    assert job.url == LINK.replace("&amp;", "&")


@pytest.mark.parametrize("body", ["<html><body>Blocked</body></html>", "not xml"])
@pytest.mark.asyncio
async def test_a_page_that_is_not_the_feed_is_an_error(body: str) -> None:
    adapter, _ = _adapter(body)
    with pytest.raises(ValueError, match="not an RSS feed"):
        await adapter.fetch_jobs()


@pytest.mark.asyncio
async def test_a_failed_request_is_an_error() -> None:
    adapter, _ = _adapter("", status=503)
    with pytest.raises(httpx.HTTPStatusError):
        await adapter.fetch_jobs()


def test_source_is_off_by_default_and_never_closes_jobs_by_absence() -> None:
    adapter, _ = _adapter("")
    caps = SOURCE_CAPABILITY_REGISTRY["freshremoteroles"]

    assert "freshremoteroles" not in IngestionSettings.model_fields["enabled_job_sources"].default
    assert not caps.enabled_by_default and not caps.requires_credentials
    assert not caps.snapshot_source and not adapter.supports_snapshot_closure()
    assert JobSourcesSettings.model_fields["freshremoteroles_rss_url"].default.startswith("https:")
