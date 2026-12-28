from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hiresense.ingestion.domain.html_stripper import strip_html
from hiresense.ingestion.domain.models import RawJobListing
from hiresense.ingestion.domain.normalizers.getonboard_places import required_places
from hiresense.ingestion.domain.seniority import SeniorityLevel

# Ids from the public /seniorities endpoint: no experience, Junior, Semi Senior,
# Senior and Expert.
_LEVEL_BY_SENIORITY_ID = {
    "1": SeniorityLevel.JUNIOR,
    "2": SeniorityLevel.JUNIOR,
    "3": SeniorityLevel.MID,
    "4": SeniorityLevel.SENIOR,
    "5": SeniorityLevel.LEAD,
}


def _stated_facts(attrs: dict[str, Any]) -> dict[str, Any]:
    """The level and applicant count the board states, omitting what it does not."""
    facts: dict[str, Any] = {}
    seniority = (attrs.get("seniority") or {}).get("data") or {}
    level = _LEVEL_BY_SENIORITY_ID.get(str(seniority.get("id")))
    if level is not None:
        facts["stated_level"] = level.value
    applicants = attrs.get("applications_count")
    if isinstance(applicants, int):
        facts["applicants"] = applicants
    return facts


class GetOnBoardNormalizer:
    def normalize(self, raw: RawJobListing) -> dict[str, Any]:
        d = raw.raw_data
        attrs = d.get("attributes", {})
        links = d.get("links", {})
        relationships = d.get("relationships", {})
        description_parts = [
            attrs.get("description", ""),
            attrs.get("projects", ""),
            attrs.get("functions", ""),
        ]
        description = strip_html("\n".join(p for p in description_parts if p))
        min_salary = attrs.get("min_salary")
        max_salary = attrs.get("max_salary")
        currency = attrs.get("currency", "USD")
        salary_range = (
            f"{currency} {min_salary}-{max_salary}/mo" if min_salary and max_salary else None
        )
        posted_date = None
        published_at = attrs.get("published_at")
        if published_at:
            try:
                posted_date = datetime.fromtimestamp(published_at, tz=timezone.utc)
            except (ValueError, TypeError, OSError):
                pass
        countries = attrs.get("countries", []) or []
        remote = attrs.get("remote", False)
        remote_modality_raw = (attrs.get("remote_modality") or "").lower()
        # Getonbrd uses "fully_remote" (from anywhere), "remote_local" (remote, but
        # only for residents of certain countries), "hybrid" and "no_remote".
        # Normalise to the three values the filter reasons about; the country
        # restriction is kept in `countries`.
        if remote and remote_modality_raw != "hybrid":
            remote_modality = "remote"
        elif remote_modality_raw == "hybrid":
            remote_modality = "hybrid"
        else:
            remote_modality = "on_site"
        clean_countries = [c for c in countries if c and c.lower() != "remote"]
        place_names = clean_countries
        if remote_modality_raw == "remote_local" and not clean_countries:
            places = required_places(attrs)
            clean_countries = list(places.countries)
            place_names = list(places.names)
        if remote_modality == "remote" and not clean_countries:
            location = "Remote"
        elif remote_modality == "remote":
            location = f"{', '.join(place_names)} (Remote)"
        elif remote_modality == "hybrid":
            location = f"{', '.join(clean_countries)} (Hybrid)" if clean_countries else "Hybrid"
        else:
            location = ", ".join(clean_countries)
        # The API exposes tags only as opaque numeric ids, which can never match a
        # candidate skill. Drop them, and keep the coarse category ("Programming")
        # out of `skills`: a lone unmatchable entry scores every job 0 and blocks
        # the scorer's fallback to the title and description text.
        tag_ids = [
            str(tag_ref.get("id") or "")
            for tag_ref in relationships.get("tags", {}).get("data", [])
        ]
        tags = [tag_id for tag_id in tag_ids if tag_id and not tag_id.isdigit()]
        category = attrs.get("category_name")
        latam_countries = (
            "Chile",
            "Colombia",
            "Mexico",
            "Argentina",
            "Peru",
            "Ecuador",
            "Venezuela",
            "Bolivia",
            "Uruguay",
            "Paraguay",
            "Costa Rica",
            "Guatemala",
            "Honduras",
            "El Salvador",
            "Nicaragua",
            "Panama",
            "Dominican Republic",
            "Cuba",
        )
        language = "es" if any(c in latam_countries for c in countries) else "en"
        company_ref = attrs.get("company") or relationships.get("company") or {}
        company_data = company_ref.get("data") if isinstance(company_ref, dict) else {}
        company_id = company_data.get("id", "") if isinstance(company_data, dict) else ""
        return {
            "title": attrs.get("title", ""),
            "company": str(attrs.get("company_name") or company_id),
            "description": description,
            "skills": tags,
            "categories": [category] if category else [],
            "location": location,
            "salary_range": salary_range,
            "url": links.get("public_url", ""),
            "language": language,
            "posted_date": posted_date,
            "remote_modality": remote_modality,
            "countries": clean_countries,
            "source_metadata": _stated_facts(attrs),
        }
