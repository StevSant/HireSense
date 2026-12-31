from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hiresense.ingestion.domain.html_stripper import strip_html
from hiresense.ingestion.domain.models import RawJobListing

_DATE_FORMAT = "%a %b %d %H:%M:%S UTC %Y"


class GlobantNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        d = raw.raw_data
        return {
            "title": d.get("title", ""),
            "company": d.get("company", ""),
            "description": strip_html(d.get("description_html", "")),
            "skills": [],
            "location": d.get("location", ""),
            "salary_range": None,
            "url": d.get("url", ""),
            "language": "en",
            "posted_date": self._posted_date(d.get("date_posted")),
            "department": None,
        }

    @staticmethod
    def _posted_date(value: str | None) -> datetime | None:
        try:
            return datetime.strptime(value or "", _DATE_FORMAT).replace(tzinfo=timezone.utc)
        except ValueError:
            return None
