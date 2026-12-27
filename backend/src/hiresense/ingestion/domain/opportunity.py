"""Derived opportunity and international-pathway classifications.

These classifications intentionally use only facts already present on a
normalized posting. They are presentation and filtering helpers, not claims
that an employer will sponsor a particular visa or that a candidate is
eligible to work in a country.
"""

from __future__ import annotations

import enum

from hiresense.ingestion.domain.job_geography import (
    is_us_location,
    names_latin_america,
    names_no_place,
)
from hiresense.ingestion.domain.level_gap import role_level
from hiresense.ingestion.domain.seniority import SeniorityLevel


class OpportunityType(str, enum.Enum):
    INTERNSHIP = "internship"
    ENTRY_LEVEL = "entry_level"
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    OTHER = "other"
    UNKNOWN = "unknown"


class InternationalPathway(str, enum.Enum):
    INTERNATIONAL = "international"
    VISA_SPONSORSHIP = "visa_sponsorship"
    WORLDWIDE_REMOTE = "worldwide_remote"
    REMOTE_LATAM = "remote_latam"
    # Any of the US routes below.
    US_MOVE = "us_move"
    US_VISA_SPONSORSHIP = "us_visa_sponsorship"
    US_INTERNSHIP = "us_internship"
    US_PAST_SPONSOR = "us_past_sponsor"
    US_VISA_NOT_REQUIRED = "us_visa_not_required"


_KNOWN_EMPLOYMENT_TYPES = {
    "full_time": OpportunityType.FULL_TIME,
    "part_time": OpportunityType.PART_TIME,
    "contract": OpportunityType.CONTRACT,
    "temporary": OpportunityType.TEMPORARY,
    "other": OpportunityType.OTHER,
}


def classify_opportunity_type(
    employment_type: str | None,
    title: str,
    description: str = "",
    stated_level: str | None = None,
) -> OpportunityType:
    """Return a stable, user-facing role type for a normalized posting."""
    normalized = (employment_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    seniority = role_level(title, description)
    # Internship wins over a source's generic full_time value because an
    # internship title is the more useful distinction for the candidate.
    if normalized in {"intern", "internship"} or seniority is SeniorityLevel.INTERN:
        return OpportunityType.INTERNSHIP
    if normalized in _KNOWN_EMPLOYMENT_TYPES:
        return _KNOWN_EMPLOYMENT_TYPES[normalized]
    if (stated_level or seniority.value) == SeniorityLevel.JUNIOR.value:
        return OpportunityType.ENTRY_LEVEL
    return OpportunityType.UNKNOWN


def is_worldwide_remote(
    remote_modality: str | None,
    countries: list[str] | None,
    location: str = "",
) -> bool:
    """Recognize remote roles that name no country, in the list or the location."""
    if remote_modality != "remote":
        return False
    return not countries and names_no_place(location or "")


def international_pathways(
    *,
    visa_sponsorship_available: bool | None,
    remote_modality: str | None,
    countries: list[str] | None,
    location: str = "",
    opportunity_type: str | None = None,
    employer_h1b_approvals: int | None = None,
    requires_existing_work_authorization: bool | None = None,
) -> list[str]:
    """Return the routes abroad this posting's own facts support.

    The US internship, past-sponsor and visa-not-required routes are leads to ask
    about, not offers, so they do not add the general ``international`` label. None
    is shown when the posting says it will not sponsor.
    """
    pathways: list[str] = []
    in_us = is_us_location(location or "", countries)
    worldwide = is_worldwide_remote(remote_modality, countries, location)
    if visa_sponsorship_available is True:
        pathways.append(InternationalPathway.VISA_SPONSORSHIP.value)
        if in_us:
            pathways.append(InternationalPathway.US_VISA_SPONSORSHIP.value)
    if worldwide:
        pathways.append(InternationalPathway.WORLDWIDE_REMOTE.value)
    if remote_modality in (None, "remote") and (
        worldwide or names_latin_america(location or "", countries)
    ):
        pathways.append(InternationalPathway.REMOTE_LATAM.value)
    if pathways:
        pathways.insert(0, InternationalPathway.INTERNATIONAL.value)
    if in_us and visa_sponsorship_available is not False:
        if opportunity_type == OpportunityType.INTERNSHIP.value:
            pathways.append(InternationalPathway.US_INTERNSHIP.value)
        if employer_h1b_approvals:
            pathways.append(InternationalPathway.US_PAST_SPONSOR.value)
        if requires_existing_work_authorization is False:
            pathways.append(InternationalPathway.US_VISA_NOT_REQUIRED.value)
    if any(route.startswith("us_") for route in pathways):
        pathways.append(InternationalPathway.US_MOVE.value)
    return pathways
