from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

from hiresense.ingestion.domain.html_stripper import strip_html
from hiresense.ingestion.domain.models import RawJobListing


class JobXmlFeedNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        d = raw.raw_data
        location = ", ".join(part for key in ("city", "state", "country") if (part := d.get(key)))
        return {
            "title": d.get("title", ""),
            "company": d.get("company", ""),
            "description": strip_html(d.get("description", "")),
            "skills": [],
            "location": location,
            "salary_range": None,
            "url": d.get("url", ""),
            "language": "en",
            "posted_date": self._posted_date(d.get("date", "")),
            "department": d.get("category") or None,
            "countries": [d["country"]] if d.get("country") else [],
        }

    @staticmethod
    def _posted_date(value: str) -> datetime | None:
        try:
            return parsedate_to_datetime(value)
        except ValueError:
            return None
