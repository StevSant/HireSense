from __future__ import annotations

import pytest

from hiresense.ingestion.adapters import ThoughtworksAdapter
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers import ThoughtworksNormalizer
from hiresense.ingestion.domain.portal_config import PortalEntry
from hiresense.shared.kernel.value_objects import SourceType


class FakeResponse:
    def __init__(self, data: dict, status_code: int = 200) -> None:
        self._data = data
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300

    def json(self) -> dict:
        return self._data

    def raise_for_status(self) -> None:
        if not self.is_success:
            raise RuntimeError(f"status {self.status_code}")


class FakeThoughtworksClient:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs) -> FakeResponse:
        self.calls.append(url)
        return FakeResponse(
            {
                "jobs": [
                    {
                        "sourceSystemId": "8042982",
                        "name": "Platform Engineer",
                        "location": "Santiago",
                        "country": "Chile",
                        "remoteEligible": True,
                        "jobFunctions": ["Technology"],
                        "updatedAt": "2026-07-01",
                    }
                ]
            }
        )


THOUGHTWORKS_URL = "https://tw.test/rest/careers/jobs"


@pytest.mark.asyncio
async def test_thoughtworks_fetches_jobs() -> None:
    client = FakeThoughtworksClient()
    adapter = ThoughtworksAdapter(http_client=client, base_url=THOUGHTWORKS_URL, timeout=10.0)
    portal = PortalEntry(
        name="Thoughtworks",
        platform="thoughtworks",
        board_id="thoughtworks",
        careers_url="https://www.thoughtworks.com/careers",
    )
    jobs = await adapter.fetch_portal(portal)
    assert len(jobs) == 1
    assert jobs[0].source_id == "8042982"
    assert jobs[0].raw_data["company"] == "Thoughtworks"
    assert adapter.source_type() == SourceType.API
    assert client.calls == [THOUGHTWORKS_URL]


def test_thoughtworks_normalizer() -> None:
    raw = RawJobListing(
        source="thoughtworks",
        source_id="8042982",
        raw_data={
            "sourceSystemId": "8042982",
            "name": "Platform Engineer",
            "location": "Santiago",
            "country": "Chile",
            "remoteEligible": True,
            "jobFunctions": ["Technology"],
            "company": "Thoughtworks",
        },
    )
    normalized = ThoughtworksNormalizer().normalize(raw)
    assert normalized["title"] == "Platform Engineer"
    assert "Remote" in normalized["location"]
    assert normalized["url"].endswith("/8042982")
