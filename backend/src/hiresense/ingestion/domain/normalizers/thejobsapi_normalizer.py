from typing import Any

from hiresense.ingestion.domain.date_parser import parse_iso_date
from hiresense.ingestion.domain.models import RawJobListing


class TheJobsApiNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        job = raw.raw_data
        locations = [loc["label"] for loc in job.get("locations") or [] if loc.get("label")]
        return {
            "title": job["title"],
            "company": job.get("organization") or "",
            "description": job.get("description_text") or "",
            "skills": [],
            "location": "; ".join(locations) or ("Remote" if job.get("remote") else ""),
            "salary_range": None,
            "url": job["url"],
            "language": "en",
            "posted_date": parse_iso_date(job.get("posted_at")),
        }
