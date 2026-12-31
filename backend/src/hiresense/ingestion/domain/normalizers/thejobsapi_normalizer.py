from typing import Any

from hiresense.ingestion.domain.date_parser import parse_iso_date
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers._import_fields import (
    as_string_list,
    build_salary_range,
    normalize_employment_type,
    normalize_remote_modality,
)


class TheJobsApiNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        job = raw.raw_data
        locations = [loc["label"] for loc in job.get("locations") or [] if loc.get("label")]
        salary = job.get("salary") or {}
        salary_range, salary_meta = build_salary_range(
            {
                "salary_min": salary.get("min"),
                "salary_max": salary.get("max"),
                "currency": salary.get("currency"),
                "period": salary.get("period"),
            }
        )
        types = as_string_list(job.get("employment_types"))
        metadata = {key: job[key] for key in ("source", "board") if job.get(key)}
        if types:
            metadata["employment_types"] = types
        return {
            "title": job["title"],
            "company": job.get("organization") or "",
            "description": job.get("description_text") or "",
            "skills": [],
            "location": "; ".join(locations) or ("Remote" if job.get("remote") else ""),
            "countries": ["United States"] if job.get("country") == "US" else [],
            "remote_modality": normalize_remote_modality(
                explicit=job.get("work_arrangement"),
                remote_flag=True if job.get("remote") is True else None,
            ),
            "employment_type": normalize_employment_type(types[0]) if types else None,
            "salary_range": salary_range,
            "source_metadata": {**metadata, **salary_meta},
            "expiry_date": parse_iso_date(job.get("valid_through")),
            "url": job["url"],
            "language": "en",
            "posted_date": parse_iso_date(job.get("posted_at")),
        }
