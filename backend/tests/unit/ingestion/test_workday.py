from __future__ import annotations

import pytest

from hiresense.ingestion.adapters import WorkdayAdapter
from hiresense.ingestion.domain import HostRateLimiter
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers import WorkdayNormalizer
from hiresense.ingestion.domain.portal_config import PortalEntry
from hiresense.shared.kernel.value_objects import SourceType

LIMITER = HostRateLimiter(min_interval=0, concurrency=2)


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


class FakeHttpClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def post(self, url: str, **kwargs) -> FakeResponse:
        self.calls.append(("POST", url))
        return FakeResponse(
            {
                "total": 1,
                "jobPostings": [
                    {
                        "title": "Senior Platform Engineer",
                        "externalPath": "JR-123",
                        "locationsText": "Mexico City, Mexico",
                        "postedOn": "2026-07-01",
                    }
                ],
            }
        )

    async def get(self, url: str, **kwargs) -> FakeResponse:
        self.calls.append(("GET", url))
        return FakeResponse(
            {
                "jobPostingInfo": {
                    "jobDescription": "<p>Build APIs at scale</p>",
                    "externalUrl": "https://example.myworkdayjobs.com/en-US/Careers/job/JR-123",
                    "jobFamily": "Engineering",
                }
            }
        )


@pytest.mark.asyncio
async def test_workday_fetches_jobs_from_portal_url() -> None:
    client = FakeHttpClient()
    adapter = WorkdayAdapter(http_client=client, timeout=10.0, limiter=LIMITER)
    portal = PortalEntry(
        name="Acme",
        platform="workday",
        board_id="https://example.myworkdayjobs.com/en-US/Careers/jobs",
        careers_url="https://example.myworkdayjobs.com/en-US/Careers/jobs",
    )
    jobs = await adapter.fetch_portal(portal)
    assert len(jobs) == 1
    assert jobs[0].source == "workday"
    assert jobs[0].source_id == "JR-123"
    assert jobs[0].raw_data["company"] == "Acme"
    assert client.calls[0] == (
        "POST",
        "https://example.myworkdayjobs.com/wday/cxs/en-US/Careers/jobs",
    )


def test_workday_source_metadata() -> None:
    adapter = WorkdayAdapter(http_client=None, timeout=10.0, limiter=LIMITER)
    assert adapter.source_name() == "workday"
    assert adapter.source_type() == SourceType.API
    assert adapter.supports_snapshot_closure() is True


def test_workday_normalizer_uses_detail_payload() -> None:
    raw = RawJobListing(
        source="workday",
        source_id="JR-123",
        raw_data={
            "title": "Senior Platform Engineer",
            "company": "Acme",
            "locationsText": "Mexico City, Mexico",
            "postedOn": "2026-07-01",
            "careers_url": "https://example.myworkdayjobs.com/en-US/Careers/jobs",
            "detail": {
                "jobPostingInfo": {
                    "jobDescription": "<p>Build APIs at scale</p>",
                    "externalUrl": "https://example.myworkdayjobs.com/en-US/Careers/job/JR-123",
                    "jobFamily": "Engineering",
                }
            },
        },
    )
    result = WorkdayNormalizer().normalize(raw)
    assert result["title"] == "Senior Platform Engineer"
    assert result["company"] == "Acme"
    assert "Build APIs at scale" in result["description"]
    assert result["location"] == "Mexico City, Mexico"
    assert result["department"] == "Engineering"


@pytest.mark.asyncio
async def test_workday_reads_details_from_a_public_careers_url() -> None:
    class PublicSiteClient(FakeHttpClient):
        async def post(self, url: str, **kwargs) -> FakeResponse:
            self.calls.append(("POST", url))
            posting = {"title": "Engineer", "externalPath": "/job/Lima/Engineer_R1"}
            return FakeResponse({"total": 1, "jobPostings": [posting]})

    client = PublicSiteClient()
    portal = PortalEntry(
        name="Acme",
        platform="workday",
        board_id="acme",
        careers_url="https://acme.wd5.myworkdayjobs.com/en-US/Careers",
    )

    (job,) = await WorkdayAdapter(http_client=client, timeout=10.0, limiter=LIMITER).fetch_portal(
        portal
    )

    base = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers"
    assert client.calls == [("POST", f"{base}/jobs"), ("GET", f"{base}/job/Lima/Engineer_R1")]
    assert job.raw_data["detail"]["jobPostingInfo"]["jobFamily"] == "Engineering"


def test_workday_normalizer_ignores_relative_posting_text() -> None:
    raw = RawJobListing(
        source="workday",
        source_id="1",
        raw_data={
            "title": "Engineer",
            "postedOn": "Posted 2 Days Ago",
            "detail": {"jobPostingInfo": {"startDate": "2026-12-24"}},
        },
    )

    assert WorkdayNormalizer().normalize(raw)["posted_date"].date().isoformat() == "2026-12-24"


@pytest.mark.asyncio
async def test_workday_pages_through_the_search_and_stops_at_the_total() -> None:
    payloads: list[dict] = []

    class PagedClient(FakeHttpClient):
        async def post(self, url: str, **kwargs) -> FakeResponse:
            payloads.append(kwargs["json"])
            offset = kwargs["json"]["offset"]
            jobs = [{"title": "E", "externalPath": f"/job/{i}"} for i in range(offset, 21)][:20]
            # Workday reports the total on the first page only.
            return FakeResponse({"total": 0 if offset else 21, "jobPostings": jobs})

    portal = PortalEntry(
        name="Acme",
        platform="workday",
        board_id="acme",
        careers_url="https://acme.wd5.myworkdayjobs.com/Careers",
        search="software engineer",
    )
    adapter = WorkdayAdapter(http_client=PagedClient(), timeout=10.0, limiter=LIMITER)

    jobs = await adapter.fetch_portal(portal)

    assert len({job.source_id for job in jobs}) == 21
    assert [(p["offset"], p["searchText"]) for p in payloads] == [
        (0, "software engineer"),
        (20, "software engineer"),
    ]


@pytest.mark.asyncio
async def test_workday_fails_the_scan_when_a_job_page_is_blocked() -> None:
    class BlockedClient(FakeHttpClient):
        async def get(self, url: str, **kwargs) -> FakeResponse:
            return FakeResponse({}, status_code=429)

    portal = PortalEntry(
        name="Acme",
        platform="workday",
        board_id="acme",
        careers_url="https://acme.wd5.myworkdayjobs.com/Careers",
    )
    adapter = WorkdayAdapter(http_client=BlockedClient(), timeout=10.0, limiter=LIMITER)

    with pytest.raises(RuntimeError, match="429"):
        await adapter.fetch_portal(portal)
