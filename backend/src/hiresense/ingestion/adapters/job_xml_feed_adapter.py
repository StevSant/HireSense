from __future__ import annotations

import asyncio
from typing import Any

from defusedxml import DefusedXmlException
from defusedxml import ElementTree as ET

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.portal_config import PortalEntry
from hiresense.shared.kernel.value_objects import SourceType


class JobXmlFeedAdapter:
    """Careers sites that publish all their openings as one job XML feed.

    ``PortalEntry.careers_url`` is the feed itself: a ``<source>`` element with
    one ``<job>`` per opening. It is the complete open set, so this source
    supports snapshot closure.
    """

    def __init__(self, http_client: Any, timeout: float) -> None:
        self._http = http_client
        self._timeout = timeout

    def supports_snapshot_closure(self) -> bool:
        return True

    def source_name(self) -> str:
        return "xml_feed"

    def source_type(self) -> SourceType:
        return SourceType.API

    async def fetch_portal(self, portal: PortalEntry) -> list[RawJobListing]:
        if not portal.careers_url:
            raise ValueError(f"XML feed portal {portal.name} requires careers_url")
        response = await self._http.get(portal.careers_url, timeout=self._timeout)
        response.raise_for_status()
        # Feeds run to tens of megabytes: parse off the event loop.
        return await asyncio.to_thread(self._parse, response.content, portal.name)

    @staticmethod
    def _parse(content: bytes, company: str) -> list[RawJobListing]:
        try:
            root = ET.fromstring(content, forbid_dtd=True)
        except (ET.ParseError, DefusedXmlException) as exc:
            raise ValueError(f"{company}: response is not a job feed") from exc
        # An error page must not read as "no openings": that would close every job.
        if root.tag != "source":
            raise ValueError(f"{company}: response is not a job feed")
        results: list[RawJobListing] = []
        for job in root.iter("job"):
            fields = {field.tag: (field.text or "").strip() for field in job}
            source_id = fields.get("referencenumber") or fields.get("requisitionid")
            if not source_id:
                continue
            results.append(
                RawJobListing(
                    source="xml_feed",
                    source_id=source_id,
                    raw_data={**fields, "company": company},
                )
            )
        return results
