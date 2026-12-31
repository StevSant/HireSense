from unittest.mock import AsyncMock, Mock

import pytest

from hiresense.ingestion.adapters import TheJobsApiAdapter
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers import TheJobsApiNormalizer
from hiresense.ingestion.domain.source_capabilities import SOURCE_CAPABILITY_REGISTRY


@pytest.mark.asyncio
async def test_sample_feed_and_original_listing() -> None:
    job = dict(
        id=123,
        title="Engineer",
        organization="Example",
        url="https://example.org/jobs/1",
        source="greenhouse",
        board="example",
        country="US",
        remote=True,
        work_arrangement="remote",
        valid_through="2027-01-31T23:59:00Z",
        employment_types=["FULL_TIME", "CONTRACTOR"],
        salary={"min": 25, "max": 32.5, "currency": "USD", "period": "HOUR"},
        locations=[{"label": "Boston, MA"}],
        description_text="Build tools",
        posted_at="2026-12-25T23:12:42.000Z",
    )
    response = Mock()
    response.json.return_value = {"jobs": [job, dict(job, id=124)], "next_cursor": "unused"}
    client = AsyncMock()
    client.get.return_value = response
    adapter = TheJobsApiAdapter(client, "https://test.example/", 1)
    [raw] = await adapter.fetch_jobs()
    client.get.assert_awaited_once_with("https://test.example/v1/demo/jobs", params={"limit": 1})
    assert not adapter.supports_snapshot_closure()
    caps = SOURCE_CAPABILITY_REGISTRY[raw.source]
    assert not caps.enabled_by_default and not caps.snapshot_source
    assert caps.closure_strategy == "url_probe"
    assert raw.source_id == "123" and raw.raw_data["source"] == "greenhouse"
    result = TheJobsApiNormalizer().normalize(raw)
    assert result["url"] == job["url"]
    assert result["company"] == "Example"
    assert result["location"] == "Boston, MA"
    assert result["description"] == "Build tools"
    assert result["posted_date"].year == 2026
    assert result["countries"] == ["United States"]
    assert result["remote_modality"] == "remote"
    assert result["expiry_date"].isoformat() == "2027-01-31T23:59:00+00:00"
    assert result["employment_type"] == "full_time"
    assert result["salary_range"] == "USD25-32.5/HOUR"
    assert result["source_metadata"] == {
        "source": "greenhouse",
        "board": "example",
        "employment_types": ["FULL_TIME", "CONTRACTOR"],
        "salary_min": 25,
        "salary_max": 32.5,
        "salary_currency": "USD",
        "salary_period": "HOUR",
    }


@pytest.mark.parametrize(
    ("arrangement", "remote", "expected"),
    [
        ("hybrid", False, "hybrid"),
        ("on-site", False, "on_site"),
        (None, False, None),
        (None, True, "remote"),
    ],
)
def test_us_location_and_work_arrangement(arrangement, remote, expected) -> None:
    job = {
        "title": "Engineer",
        "url": "https://example.org/jobs/1",
        "country": "US",
        "locations": [{"label": "Boston, MA"}],
        "work_arrangement": arrangement,
        "remote": remote,
    }
    raw = RawJobListing(source="thejobsapi", source_id="1", raw_data=job)
    result = TheJobsApiNormalizer().normalize(raw)
    assert result["countries"] == ["United States"]
    assert result["remote_modality"] == expected
    assert result["expiry_date"] is None
    assert result["salary_range"] is None
    assert result["employment_type"] is None


@pytest.mark.asyncio
async def test_failed_request_stops_feed() -> None:
    response = Mock()
    response.raise_for_status.side_effect = RuntimeError("rate limited")
    client = AsyncMock()
    client.get.return_value = response
    with pytest.raises(RuntimeError, match="rate limited"):
        await TheJobsApiAdapter(client, "https://test.example", 10).fetch_jobs()
    client.get.assert_awaited_once()
    response.json.assert_not_called()
