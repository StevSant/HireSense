from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from defusedxml import DefusedXmlException
from defusedxml import ElementTree as ET

from hiresense.ingestion.domain.host_rate_limiter import HostRateLimiter
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.portal_config import PortalEntry
from hiresense.shared.kernel.value_objects import SourceType

_HTTP_GONE = (404, 410)


class GlobantAdapter:
    """Globant careers site (SuccessFactors career site builder).

    The sitemap lists every open job, and each job page carries schema.org
    fields, so this source supports snapshot closure.
    """

    def __init__(
        self,
        http_client: Any,
        sitemap_url: str,
        timeout: float,
        *,
        limiter: HostRateLimiter,
    ) -> None:
        self._http = http_client
        self._sitemap_url = sitemap_url
        self._timeout = timeout
        self._limiter = limiter

    def supports_snapshot_closure(self) -> bool:
        return True

    def source_name(self) -> str:
        return "globant"

    def source_type(self) -> SourceType:
        return SourceType.SCRAPER

    async def fetch_portal(self, portal: PortalEntry) -> list[RawJobListing]:
        response = await self._http.get(self._sitemap_url, timeout=self._timeout)
        response.raise_for_status()
        urls = self._job_urls(response.content)
        jobs = await asyncio.gather(*(self._fetch_job(url, portal.name) for url in urls))
        return [job for job in jobs if job is not None]

    async def fetch_jobs(self, board_id: str, company_name: str) -> list[RawJobListing]:
        portal = PortalEntry(name=company_name, platform="globant", board_id=board_id)
        return await self.fetch_portal(portal)

    def _job_urls(self, sitemap: bytes) -> list[str]:
        try:
            root = ET.fromstring(sitemap, forbid_dtd=True)
        except (ET.ParseError, DefusedXmlException) as exc:
            raise ValueError("Globant: response is not a sitemap") from exc
        if not root.tag.endswith("urlset"):
            raise ValueError("Globant: response is not a sitemap")
        urls = (loc.text.strip() for loc in root.iter() if loc.tag.endswith("}loc") and loc.text)
        return list(dict.fromkeys(url for url in urls if self._is_job_page(url)))

    def _is_job_page(self, url: str) -> bool:
        """Only job pages of the careers site itself: a sitemap must not be able
        to point the server at another host."""
        site, page = urlsplit(self._sitemap_url), urlsplit(url)
        return (page.scheme, page.netloc) == (site.scheme, site.netloc) and page.path.startswith(
            "/job/"
        )

    async def _fetch_job(self, url: str, company: str) -> RawJobListing | None:
        async with self._limiter.slot(url):
            response = await self._http.get(url, timeout=self._timeout, follow_redirects=False)
        # Closed since the sitemap was built. Any other failure fails the scan,
        # so a job is never taken for removed because its page did not load.
        if response.status_code in _HTTP_GONE:
            return None
        response.raise_for_status()
        page = BeautifulSoup(response.text, "html.parser")
        title = page.select_one("[itemprop=title]")
        location = page.select_one(".jobGeoLocation")
        description = page.select_one("[itemprop=description]")
        posted = page.select_one("meta[itemprop=datePosted]")
        return RawJobListing(
            source="globant",
            source_id=url.rstrip("/").rsplit("/", 1)[-1],
            raw_data={
                "title": title.get_text(" ", strip=True) if title else "",
                "company": company,
                "url": url,
                "location": location.get_text(" ", strip=True) if location else "",
                "description_html": str(description) if description else "",
                "date_posted": posted.get("content") if posted else None,
            },
        )
