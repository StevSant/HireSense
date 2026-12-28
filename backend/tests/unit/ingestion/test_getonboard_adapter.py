from __future__ import annotations

import asyncio

import pytest

from hiresense.ingestion.adapters import GetOnBoardAdapter
from hiresense.ingestion.domain.normalizers import GetOnBoardNormalizer


class FakeResponse:
    def __init__(self, data: dict) -> None:
        self._data = data
        self.status_code = 200

    def json(self) -> dict:
        return self._data

    def raise_for_status(self) -> None:
        pass


class FakeHttpClient:
    """Returns the jobs page for any non-company URL and a company resource for
    /companies/{id}. Records every fetched URL so we can assert caching."""

    def __init__(self, jobs_page: dict, company_names: dict[str, str]) -> None:
        self._jobs_page = jobs_page
        self._company_names = company_names
        self.calls: list[str] = []

    async def get(self, url: str, **kwargs) -> FakeResponse:
        self.calls.append(url)
        if "/companies/" in url:
            cid = url.rsplit("/", 1)[1]
            return FakeResponse(
                {"data": {"id": cid, "attributes": {"name": self._company_names.get(cid, "")}}}
            )
        return FakeResponse(self._jobs_page)


def _jobs_page(*company_ids: int) -> dict:
    return {
        "data": [
            {
                "id": f"job-{cid}",
                "type": "job",
                "attributes": {
                    "title": "Dev",
                    "company": {"data": {"id": cid, "type": "company"}},
                    "remote": True,
                    "remote_modality": "remote_local",
                    "countries": [],
                    "description": "desc",
                },
                "links": {"public_url": f"https://www.getonbrd.com/jobs/job-{cid}"},
                "relationships": {"tags": {"data": []}},
            }
            for cid in company_ids
        ],
        "meta": {"total_pages": 1},
    }


@pytest.mark.asyncio
async def test_getonboard_resolves_company_name_into_attributes() -> None:
    http = FakeHttpClient(_jobs_page(9458), {"9458": "BC Tecnología"})
    adapter = GetOnBoardAdapter(http_client=http, base_url="https://api", categories=None)

    jobs = await adapter.fetch_jobs()

    assert jobs[0].raw_data["attributes"]["company_name"] == "BC Tecnología"
    # The normalizer must then surface the resolved name as the company.
    out = GetOnBoardNormalizer().normalize(jobs[0])
    assert out["company"] == "BC Tecnología"


@pytest.mark.asyncio
async def test_getonboard_caches_company_lookups() -> None:
    # Two jobs share a company id → only one /companies fetch.
    http = FakeHttpClient(_jobs_page(9458, 9458), {"9458": "BC Tecnología"})
    adapter = GetOnBoardAdapter(http_client=http, base_url="https://api", categories=None)

    await adapter.fetch_jobs()

    company_calls = [u for u in http.calls if "/companies/" in u]
    assert company_calls == ["https://api/companies/9458"]


@pytest.mark.asyncio
async def test_getonboard_company_unresolved_leaves_blank() -> None:
    # Company fetch yields no name → preserve the source company id as a stable fallback.
    http = FakeHttpClient(_jobs_page(123), {})  # 123 not in name map
    adapter = GetOnBoardAdapter(http_client=http, base_url="https://api", categories=None)

    jobs = await adapter.fetch_jobs()

    assert "company_name" not in jobs[0].raw_data["attributes"]
    out = GetOnBoardNormalizer().normalize(jobs[0])
    assert out["company"] == "123"


class _RichCompanyHttpClient:
    """Returns a full company profile for /companies/{id} so the adapter has
    description/long_description/web/country to capture."""

    def __init__(self, jobs_page: dict, attributes: dict) -> None:
        self._jobs_page = jobs_page
        self._attributes = attributes

    async def get(self, url: str, **kwargs) -> FakeResponse:
        if "/companies/" in url:
            cid = url.rsplit("/", 1)[1]
            return FakeResponse({"data": {"id": cid, "attributes": self._attributes}})
        return FakeResponse(self._jobs_page)


class _RecordingSink:
    def __init__(self) -> None:
        self.records: list[dict] = []

    def record(self, **kwargs) -> None:
        self.records.append(kwargs)


@pytest.mark.asyncio
async def test_getonboard_captures_company_profile_to_sink() -> None:
    attributes = {
        "name": "BC Tecnología",
        "description": "Somos una consultora de TI.",
        "long_description": "<p>Más de 6 años de experiencia.</p>",
        "web": "https://bctecnologia.cl",
        "country": "Chile",
    }
    sink = _RecordingSink()
    adapter = GetOnBoardAdapter(
        http_client=_RichCompanyHttpClient(_jobs_page(9458), attributes),
        base_url="https://api",
        categories=None,
        profile_sink=sink,
    )

    await adapter.fetch_jobs()

    assert len(sink.records) == 1
    record = sink.records[0]
    assert record["company_name"] == "BC Tecnología"
    assert record["source"] == "getonboard"
    assert record["website"] == "https://bctecnologia.cl"
    assert record["headquarters"] == "Chile"
    # Short + stripped long description, plain text (no HTML tags).
    assert "Somos una consultora de TI." in record["description"]
    assert "Más de 6 años de experiencia." in record["description"]
    assert "<p>" not in record["description"]


@pytest.mark.asyncio
async def test_getonboard_profile_capture_respects_char_limit() -> None:
    attributes = {"name": "BC", "description": "x" * 5000}
    sink = _RecordingSink()
    adapter = GetOnBoardAdapter(
        http_client=_RichCompanyHttpClient(_jobs_page(9458), attributes),
        base_url="https://api",
        categories=None,
        profile_sink=sink,
        profile_char_limit=100,
    )

    await adapter.fetch_jobs()

    # Truncated to the limit (+ the single ellipsis marker).
    assert len(sink.records[0]["description"]) <= 101


@pytest.mark.asyncio
async def test_getonboard_without_sink_still_resolves_name() -> None:
    # No profile_sink wired → capture is a no-op, name resolution unaffected.
    http = FakeHttpClient(_jobs_page(9458), {"9458": "BC Tecnología"})
    adapter = GetOnBoardAdapter(http_client=http, base_url="https://api", categories=None)

    jobs = await adapter.fetch_jobs()

    assert jobs[0].raw_data["attributes"]["company_name"] == "BC Tecnología"


class _ConcurrencyTrackingClient:
    """Records the peak number of concurrent /companies/{id} calls in flight."""

    def __init__(self, jobs_page: dict, company_names: dict[str, str]) -> None:
        self._jobs_page = jobs_page
        self._company_names = company_names
        self.inflight = 0
        self.max_inflight = 0
        self.company_calls = 0

    async def get(self, url: str, **kwargs) -> FakeResponse:
        if "/companies/" not in url:
            return FakeResponse(self._jobs_page)
        self.company_calls += 1
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        try:
            await asyncio.sleep(0.02)  # hold the slot so overlap is observable
        finally:
            self.inflight -= 1
        cid = url.rsplit("/", 1)[1]
        return FakeResponse(
            {"data": {"id": cid, "attributes": {"name": self._company_names.get(cid, "")}}}
        )


@pytest.mark.asyncio
async def test_getonboard_resolves_companies_concurrently_within_bound() -> None:
    names = {str(cid): f"Company {cid}" for cid in (1, 2, 3, 4)}
    http = _ConcurrencyTrackingClient(_jobs_page(1, 2, 3, 4), names)
    adapter = GetOnBoardAdapter(
        http_client=http, base_url="https://api", categories=None, company_concurrency=2
    )

    jobs = await adapter.fetch_jobs()

    # One round-trip per DISTINCT company, run in parallel but capped at 2.
    assert http.company_calls == 4
    assert http.max_inflight == 2  # concurrent (>1) yet never above the bound
    assert {j.raw_data["attributes"]["company_name"] for j in jobs} == set(names.values())


@pytest.mark.asyncio
async def test_getonboard_uses_the_company_sent_with_the_listing() -> None:
    page = _jobs_page(9458)
    page["data"][0]["attributes"]["company"]["data"]["attributes"] = {"name": "BC Tecnología"}
    http = FakeHttpClient(page, {})
    sink = _RecordingSink()
    adapter = GetOnBoardAdapter(http_client=http, base_url="https://api", profile_sink=sink)

    jobs = await adapter.fetch_jobs()

    assert jobs[0].raw_data["attributes"]["company_name"] == "BC Tecnología"
    assert not [url for url in http.calls if "/companies/" in url]
    assert [record["company_name"] for record in sink.records] == ["BC Tecnología"]


@pytest.mark.asyncio
async def test_getonboard_retries_a_failed_company_lookup_on_the_next_fetch() -> None:
    names: dict[str, str] = {}
    adapter = GetOnBoardAdapter(
        http_client=FakeHttpClient(_jobs_page(9458), names), base_url="https://api"
    )
    await adapter.fetch_jobs()

    names["9458"] = "BC Tecnología"
    jobs = await adapter.fetch_jobs()

    assert "company_name" in jobs[0].raw_data["attributes"]


@pytest.mark.asyncio
async def test_getonboard_asks_for_the_names_of_the_allowed_places() -> None:
    requested: list[dict] = []

    class _RecordingClient(FakeHttpClient):
        async def get(self, url: str, **kwargs) -> FakeResponse:
            requested.append(kwargs.get("params") or {})
            return await super().get(url, **kwargs)

    http = _RecordingClient(_jobs_page(1), {"1": "Acme"})
    await GetOnBoardAdapter(http_client=http, base_url="https://api").fetch_jobs()

    assert "location_tenants" in requested[0]["expand"]
    assert "location_regions" in requested[0]["expand"]
