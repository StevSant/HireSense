from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import feedparser

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.shared.kernel.value_objects import SourceType

logger = logging.getLogger(__name__)


class WeWorkRemotelyAdapter:
    """We Work Remotely RSS: the site-wide feed plus one feed per chosen category.

    The site-wide feed holds only the ten newest jobs of each category, so most
    jobs are found only in the category feeds.
    """

    def __init__(
        self, http_client: Any, rss_url: str, category_rss_urls: list[str] | None = None
    ) -> None:
        self._http = http_client
        self._rss_urls: list[str] = list(dict.fromkeys([rss_url, *(category_rss_urls or [])]))
        self.last_parse_failures = 0

    def supports_snapshot_closure(self) -> bool:
        return False

    def source_name(self) -> str:
        return "weworkremotely"

    def source_type(self) -> SourceType:
        return SourceType.RSS

    async def fetch_jobs(self, filters: dict[str, Any] | None = None) -> list[RawJobListing]:
        results = await asyncio.gather(
            *(self._fetch_feed(url) for url in self._rss_urls), return_exceptions=True
        )
        jobs: dict[str, RawJobListing] = {}
        errors: list[BaseException] = []
        for url, result in zip(self._rss_urls, results, strict=True):
            if isinstance(result, BaseException):
                logger.warning("We Work Remotely feed %s failed: %r", url, result)
                errors.append(result)
                continue
            for job in result:
                jobs.setdefault(job.source_id, job)
        self.last_parse_failures = len(errors)
        if len(errors) == len(self._rss_urls):
            raise errors[0]
        return list(jobs.values())

    async def _fetch_feed(self, url: str) -> list[RawJobListing]:
        response = await self._http.get(url)
        response.raise_for_status()
        # Category feeds run to megabytes: parse off the event loop.
        return await asyncio.to_thread(self._parse, response.text)

    def _parse(self, text: str) -> list[RawJobListing]:
        feed = feedparser.parse(text)
        if not feed.get("version"):
            raise ValueError("We Work Remotely: response is not an RSS feed")
        jobs: list[RawJobListing] = []
        for entry in feed.entries:
            # The link's query names the feed it came from, so it differs between
            # feeds for the same job.
            link = urlunsplit(urlsplit(str(entry.get("link", "")))._replace(query="", fragment=""))
            slug = link.rstrip("/").rsplit("/", 1)[-1]
            if not slug:
                continue
            jobs.append(
                RawJobListing(
                    source=self.source_name(),
                    source_id=slug,
                    raw_data={
                        "title": entry.get("title", ""),
                        "link": link,
                        "published": entry.get("published", ""),
                        "expires_at": entry.get("expires_at", ""),
                        "summary": entry.get("summary", ""),
                        "category": entry.get("category", ""),
                        "region": entry.get("region", ""),
                        "country": entry.get("country", ""),
                        "type": entry.get("type", ""),
                        "skills": entry.get("skills", ""),
                    },
                )
            )
        return jobs
