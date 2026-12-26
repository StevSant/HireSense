from unittest.mock import AsyncMock, Mock

import pytest

from hiresense.ingestion.adapters import TheJobsApiAdapter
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
    assert raw.source_id == "123" and raw.raw_data["source"] == "greenhouse"
    result = TheJobsApiNormalizer().normalize(raw)
    assert result["url"] == job["url"]
    assert result["company"] == "Example"
    assert result["location"] == "Boston, MA"
    assert result["description"] == "Build tools"
    assert result["posted_date"].year == 2026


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
