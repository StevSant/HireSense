from __future__ import annotations

from typing import Any

from hiresense.ingestion.domain.date_parser import parse_iso_date
from hiresense.ingestion.domain.iso_country_names import ISO_COUNTRY_NAMES
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers._import_fields import normalize_employment_type


class FreshRemoteRolesNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        job = raw.raw_data
        return {
            "title": job["title"],
            "company": job["company"],
            "description": job["description"],
            "skills": job["technologies"],
            "location": job["location"] or "Remote",
            # Names, not codes: the "can I apply from here" check compares names
            # and treats a stated list as complete.
            "countries": [ISO_COUNTRY_NAMES.get(code, code) for code in job["countries"]],
            "remote_modality": "remote",
            "employment_type": normalize_employment_type(job["employment_type"]),
            "salary_range": job["salary"] or None,
            "source_metadata": _salary_metadata(job["salary_ranges"]),
            "url": job["link"],
            "language": "en",
            "posted_date": parse_iso_date(job["published"]),
        }


def _salary_metadata(ranges: list[dict[str, str]]) -> dict[str, Any]:
    """Structured salary, only when the posting states a single range.

    Several ranges are per-location alternatives; picking one would mislead.
    """
    if len(ranges) != 1:
        return {}
    [salary] = ranges
    fields: dict[str, Any] = {
        "salary_min": _number(salary["min"]),
        "salary_max": _number(salary["max"]),
        "salary_currency": salary["currency"],
        "salary_period": salary["interval"],
    }
    return {key: value for key, value in fields.items() if value not in (None, "")}


def _number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None
