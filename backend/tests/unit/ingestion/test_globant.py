from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from hiresense.ingestion.adapters import GlobantAdapter
from hiresense.ingestion.domain import HostRateLimiter
from hiresense.ingestion.domain.normalizers import GlobantNormalizer
from hiresense.ingestion.domain.portal_config import PortalEntry

SITEMAP_URL = "https://globant.test/sitemap.xml"
PORTAL = PortalEntry(name="Globant", platform="globant", board_id="globant")
SITEMAP = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://globant.test/</loc></url>
<url><loc>https://globant.test/job/Lima-Dev%2C-Senior/101/</loc></url>
<url><loc>https://globant.test/job/Gone/102/</loc></url>
</urlset>"""
PAGE = """<h1 itemprop="title">Developer, Senior</h1>
<span class="jobGeoLocation">Lima, LIM, PE</span>
<meta itemprop="datePosted" content="Fri Dec 04 02:00:00 UTC 2026"/>
<span itemprop="description"><p>Build <b>APIs</b></p></span>"""


def _adapter(pages: dict[str, httpx.Response]) -> GlobantAdapter:
    transport = httpx.MockTransport(lambda request: pages[request.url.raw_path.decode()])
    client = httpx.AsyncClient(transport=transport)
    return GlobantAdapter(
        client, SITEMAP_URL, timeout=5.0, limiter=HostRateLimiter(min_interval=0, concurrency=2)
    )


@pytest.mark.asyncio
async def test_reads_the_open_jobs_listed_in_the_sitemap() -> None:
    adapter = _adapter(
        {
            "/sitemap.xml": httpx.Response(200, text=SITEMAP),
            "/job/Lima-Dev%2C-Senior/101/": httpx.Response(200, text=PAGE),
            "/job/Gone/102/": httpx.Response(404),
        }
    )

    (raw,) = await adapter.fetch_portal(PORTAL)
    job = GlobantNormalizer().normalize(raw)

    assert raw.source_id == "101"
    assert job["title"] == "Developer, Senior"
    assert job["company"] == "Globant"
    assert job["location"] == "Lima, LIM, PE"
    assert job["url"] == "https://globant.test/job/Lima-Dev%2C-Senior/101/"
    assert "Build APIs" in job["description"]
    assert job["posted_date"] == datetime(2026, 12, 4, 2, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_a_failing_job_page_fails_the_scan_instead_of_closing_jobs() -> None:
    adapter = _adapter(
        {
            "/sitemap.xml": httpx.Response(200, text=SITEMAP),
            "/job/Lima-Dev%2C-Senior/101/": httpx.Response(503),
            "/job/Gone/102/": httpx.Response(404),
        }
    )

    with pytest.raises(httpx.HTTPStatusError):
        await adapter.fetch_portal(PORTAL)


@pytest.mark.asyncio
async def test_a_page_that_is_not_the_sitemap_is_an_error() -> None:
    adapter = _adapter({"/sitemap.xml": httpx.Response(200, text="<html>Moved</html>")})

    with pytest.raises(ValueError, match="sitemap"):
        await adapter.fetch_portal(PORTAL)
