from typing import Any

from hiresense.ingestion.domain.models import RawJobListing
from hiresense.shared.kernel.value_objects import SourceType


class TheJobsApiAdapter:
    """Fetch one page of the keyless daily sample."""

    def __init__(self, http_client: Any, base_url: str, limit: int) -> None:
        self._http = http_client
        self._url = base_url.rstrip("/") + "/v1/demo/jobs"
        self._limit = limit

    def supports_snapshot_closure(self) -> bool:
        return False

    def source_name(self) -> str:
        return "thejobsapi"

    def source_type(self) -> SourceType:
        return SourceType.API

    async def fetch_jobs(self, filters: dict[str, Any] | None = None) -> list[RawJobListing]:
        response = await self._http.get(self._url, params={"limit": self._limit})
        response.raise_for_status()
        return [
            RawJobListing(source=self.source_name(), source_id=str(job["id"]), raw_data=job)
            for job in response.json()["jobs"][: self._limit]
            if job.get("id") and job.get("url") and job.get("title")
        ]
