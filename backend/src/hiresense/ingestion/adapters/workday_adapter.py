from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import urlparse

from hiresense.ingestion.domain.host_rate_limiter import HostRateLimiter
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.portal_config import PortalEntry
from hiresense.shared.kernel.value_objects import SourceType

_PAGE_SIZE = 20
_HTTP_GONE = (404, 410)


class WorkdayAdapter:
    """Workday public recruiting API.

    Accepts either a full careers URL in ``PortalEntry.careers_url`` or a full
    jobs endpoint/base URL in ``board_id``. It fetches the paginated job list
    and then enriches each row with the public detail payload when available.
    """

    def __init__(self, http_client: Any, timeout: float, *, limiter: HostRateLimiter) -> None:
        self._http = http_client
        self._timeout = timeout
        # Workday blocks clients that page or open jobs too fast.
        self._limiter = limiter

    def supports_snapshot_closure(self) -> bool:
        return True

    def source_name(self) -> str:
        return "workday"

    def source_type(self) -> SourceType:
        return SourceType.API

    async def fetch_portal(self, portal: PortalEntry) -> list[RawJobListing]:
        list_url = self._jobs_endpoint(portal)
        postings: list[dict[str, Any]] = []
        total = 1
        while len(postings) < total:
            page = await self._fetch_page(list_url, portal.search, len(postings))
            # Only the first page reports the total reliably.
            total = total if postings else int(page.get("total") or 0)
            found = page.get("jobPostings") or []
            if not found:
                break
            postings.extend(found)

        detail_base = list_url.rsplit("/jobs", 1)[0]
        return list(
            await asyncio.gather(*(self._fetch_job(job, portal, detail_base) for job in postings))
        )

    async def _fetch_page(self, url: str, search: str, offset: int) -> dict[str, Any]:
        payload = {"limit": _PAGE_SIZE, "offset": offset, "searchText": search}
        async with self._limiter.slot(url):
            response = await self._http.post(url, json=payload, timeout=self._timeout)
        response.raise_for_status()
        return response.json()

    async def _fetch_job(
        self, job: dict[str, Any], portal: PortalEntry, detail_base: str
    ) -> RawJobListing:
        source_id = str(next(iter(job.get("bulletFields") or []), "") or job.get("title") or "")
        external_path = str(job.get("externalPath") or "").strip()
        detail = None
        if external_path:
            # externalPath usually starts with "/job/" already.
            path = external_path.lstrip("/")
            url = f"{detail_base}/{path if path.startswith('job/') else 'job/' + path}"
            async with self._limiter.slot(url):
                response = await self._http.get(url, timeout=self._timeout)
            if response.status_code not in _HTTP_GONE:
                # A blocked request must fail the scan, not store a job without a description.
                response.raise_for_status()
                detail = response.json()
        return RawJobListing(
            source="workday",
            source_id=external_path or source_id,
            raw_data={
                **job,
                "company": portal.name,
                "detail": detail,
                "careers_url": portal.careers_url,
            },
        )

    def _jobs_endpoint(self, portal: PortalEntry) -> str:
        candidate = (portal.careers_url or portal.board_id).strip()
        if not candidate:
            raise ValueError(f"Workday portal {portal.name} is missing careers_url/board_id")
        parsed = urlparse(candidate)
        if parsed.scheme and parsed.netloc:
            parts = [p for p in parsed.path.split("/") if p]
            if parts[:2] == ["wday", "cxs"]:
                return candidate
            if "jobs" in parts:
                jobs_idx = parts.index("jobs")
                if jobs_idx >= 2:
                    tenant = parts[jobs_idx - 2]
                    site = parts[jobs_idx - 1]
                    return f"{parsed.scheme}://{parsed.netloc}/wday/cxs/{tenant}/{site}/jobs"
            if parsed.netloc.endswith(".myworkdayjobs.com") and parts:
                # Public careers URL: {tenant}.{shard}.myworkdayjobs.com[/{locale}]/{site}
                tenant = parsed.netloc.split(".")[0]
                return f"{parsed.scheme}://{parsed.netloc}/wday/cxs/{tenant}/{parts[-1]}/jobs"
            raise ValueError(f"Unsupported Workday careers URL for {portal.name}: {candidate}")
        return candidate
