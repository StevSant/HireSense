from __future__ import annotations

import re

from hiresense.ingestion.domain.job_geography import (
    is_latin_american_country,
    is_us_location,
    names_latin_america,
    names_no_place,
)
from hiresense.ingestion.domain.models import NormalizedJob

# Bare "remote" is deliberately not here: a posting can be remote yet restricted
# to a country ("Remote (US)").
_OPEN_KEYWORDS = ("worldwide", "anywhere", "global")
# "Anywhere in the US" is open to the US only.
_ANYWHERE_IN_US = re.compile(r"\banywhere in (?:the )?(?:united states|usa?\b|u\.s\.)")
# Parenthetical qualifiers about work mode or employment type, not geography.
_NON_GEO_QUALIFIERS = (
    "remote",
    "onsite",
    "on-site",
    "on site",
    "hybrid",
    "full",
    "part",
    "contract",
    "freelance",
    "permanent",
    "temporary",
    "intern",
)
_ALTERNATIVE = re.compile(r"[;|/\n]|\bor\b")


def _open_everywhere(location: str) -> bool:
    text = _ANYWHERE_IN_US.sub("united states", location)
    if any(keyword in text for keyword in _OPEN_KEYWORDS):
        return True
    # "NYC or Remote": one of the alternatives is remote and names no place.
    return any("remote" in part and names_no_place(part) for part in _ALTERNATIVE.split(text))


def _us_takes_foreigners(job: NormalizedJob) -> bool:
    if job.visa_sponsorship_available is not None:
        return job.visa_sponsorship_available
    return job.requires_existing_work_authorization is False


def _has_geo_lock(location: str) -> bool:
    """Whether a parenthetical restricts the role to a place, as in "Remote (US)"."""
    qualifiers = (q.strip() for q in re.findall(r"\(([^)]*)\)", location))
    return any(
        q and not any(word in q for word in (*_OPEN_KEYWORDS, *_NON_GEO_QUALIFIERS))
        for q in qualifiers
    )


def can_apply_from(job: NormalizedJob, country: str) -> bool:
    """Whether someone living in ``country`` can realistically take the job.

    A US job counts only when the posting offers visa sponsorship or says no US
    visa is needed. Other foreign places written as plain text still pass, because
    boards such as LinkedIn accept applications from abroad for them.
    """
    home = country.strip().lower()
    listed = [c.strip().lower() for c in job.countries or []]
    # The original case matters to the US check, which reads codes like "US".
    location = job.location or ""
    text = location.lower()
    if home in listed or (not listed and home in text):
        return True
    if is_us_location(location, job.countries):
        if is_us_location("", [home]):
            return True
        if not listed and (_open_everywhere(text) or _open_to_region(location, home)):
            return True
        return _us_takes_foreigners(job)
    # A structured country list is authoritative.
    if listed:
        return False
    if job.remote_modality == "remote" or not text or _open_everywhere(text):
        return True
    return _open_to_region(location, home) or not _has_geo_lock(text)


def _open_to_region(location: str, home: str) -> bool:
    return is_latin_american_country(home) and names_latin_america(location)
