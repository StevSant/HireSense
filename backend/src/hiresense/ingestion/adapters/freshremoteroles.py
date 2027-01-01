from __future__ import annotations

import asyncio
from typing import Any
from xml.etree.ElementTree import Element

from defusedxml import DefusedXmlException
from defusedxml import ElementTree as ET

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.shared.kernel.value_objects import SourceType

_NS = "{https://freshremoteroles.com/ns/jobs/v1}"
_SALARY_FIELDS = ("min", "max", "currency", "interval")


class FreshRemoteRolesAdapter:
    """FreshRemoteRoles RSS feed: fully remote jobs from the past seven days.

    The feed is a rolling window capped by size, so a job leaving it says
    nothing about the job being closed.
    """

    def __init__(self, http_client: Any, rss_url: str, directions: list[str]) -> None:
        self._http = http_client
        self._rss_url = rss_url
        self._directions = frozenset(directions)

    def supports_snapshot_closure(self) -> bool:
        return False

    def source_name(self) -> str:
        return "freshremoteroles"

    def source_type(self) -> SourceType:
        return SourceType.RSS

    async def fetch_jobs(self, filters: dict[str, Any] | None = None) -> list[RawJobListing]:
        response = await self._http.get(self._rss_url)
        response.raise_for_status()
        # The feed runs to about ten megabytes: parse off the event loop.
        return await asyncio.to_thread(self._parse, response.content)

    def _parse(self, content: bytes) -> list[RawJobListing]:
        try:
            root = ET.fromstring(content, forbid_dtd=True)
        except (ET.ParseError, DefusedXmlException) as exc:
            raise ValueError("FreshRemoteRoles: response is not an RSS feed") from exc
        if root.tag != "rss":
            raise ValueError("FreshRemoteRoles: response is not an RSS feed")
        jobs: dict[str, RawJobListing] = {}
        for item in root.iter("item"):
            guid = _text(item, "guid")
            fields = _job_fields(item)
            if not (guid and fields["title"] and fields["link"]) or guid in jobs:
                continue
            if self._directions and fields["direction"] not in self._directions:
                continue
            jobs[guid] = RawJobListing(
                source=self.source_name(), source_id=guid, raw_data={"guid": guid, **fields}
            )
        return list(jobs.values())


def _job_fields(item: Element) -> dict[str, Any]:
    employment_type = item.find(f"{_NS}employment_type")
    return {
        "title": _text(item, f"{_NS}title"),
        "company": _text(item, f"{_NS}company"),
        # The feed's terms ask that listings link to this page.
        "link": _text(item, "link"),
        "published": _text(item, f"{_NS}published_at"),
        "description": _text(item, f"{_NS}description"),
        "direction": _text(item, f"{_NS}direction"),
        "location": _text(item, f"{_NS}location"),
        "countries": _texts(item, f"{_NS}country"),
        "employment_type": "" if employment_type is None else employment_type.get("code", ""),
        "technologies": _texts(item, f"{_NS}technology"),
        "salary": _text(item, f"{_NS}salary"),
        "salary_ranges": [
            {name: _text(salary, f"{_NS}{name}") for name in _SALARY_FIELDS}
            for salary in item.iterfind(f"{_NS}salary_range")
        ],
    }


def _text(element: Element, tag: str) -> str:
    return (element.findtext(tag) or "").strip()


def _texts(element: Element, tag: str) -> list[str]:
    return [text for child in element.iterfind(tag) if (text := (child.text or "").strip())]
