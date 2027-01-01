from __future__ import annotations

from typing import Any

from hiresense.ingestion.domain.html_stripper import strip_html
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers._import_fields import (
    normalize_employment_type,
    parse_posted_date,
)
from hiresense.ingestion.domain.normalizers.countries_from_flags import countries_from_flags
from hiresense.ingestion.domain.normalizers.split_sentence_list import split_sentence_list


class WeWorkRemotelyNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        d = raw.raw_data
        title_raw = d.get("title", "")
        company, title = _split_title(title_raw)
        region = d.get("region", "")
        location = region if region else "Remote"
        skills = split_sentence_list(d.get("skills", ""))
        category = d.get("category", "")
        if category and category not in skills:
            skills.append(category)
        return {
            "title": title,
            "company": company,
            "description": strip_html(d.get("summary", "")),
            "skills": skills,
            "location": location,
            # Set when the job takes candidates from these countries only, even
            # though its region still says "Anywhere in the World".
            "countries": countries_from_flags(d.get("country", "")),
            "employment_type": normalize_employment_type(d.get("type") or None),
            "salary_range": None,
            "url": d.get("link", ""),
            "language": "en",
            "posted_date": parse_posted_date(d.get("published")),
            "expiry_date": parse_posted_date(d.get("expires_at")),
        }


def _split_title(title: str) -> tuple[str, str]:
    """Split 'Company: Job Title' into (company, title)."""
    if ": " in title:
        company, _, job_title = title.partition(": ")
        return company.strip(), job_title.strip()
    return "", title.strip()
