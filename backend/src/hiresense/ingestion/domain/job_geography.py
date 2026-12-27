"""Conservative geography checks over free-text job locations."""

from __future__ import annotations

import re

_US_STATES = (
    "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|"
    "NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
)
# Codes are matched case-sensitively, so "join us" and "in" are not places.
_US_CODE = re.compile(rf"\b(?:US|USA|U\.S\.A?\.?)(?![\w])|,\s*(?:{_US_STATES})\b")
_US_NAME = re.compile(
    r"\bunited states\b|\bsan francisco\b|\bnew york\b|\bseattle\b|\bbay area\b", re.IGNORECASE
)
_LATAM_REGION = re.compile(
    r"\blatam\b|\blatin america\b|\blatinoam[eé]rica\b|\bsouth america\b|\bamericas\b",
    re.IGNORECASE,
)
_LATAM_COUNTRIES = frozenset(
    {
        "argentina",
        "bolivia",
        "brazil",
        "chile",
        "colombia",
        "costa rica",
        "dominican republic",
        "ecuador",
        "el salvador",
        "guatemala",
        "honduras",
        "mexico",
        "nicaragua",
        "panama",
        "paraguay",
        "peru",
        "uruguay",
        "venezuela",
    }
)
# Fewer countries than this is a restriction to those countries, not a region.
_MIN_COUNTRIES_FOR_REGION = 3
_WORLDWIDE = re.compile(r"\b(?:worldwide|anywhere|global(?:ly)?)\b", re.IGNORECASE)
_REMOTE_FILLER = re.compile(r"\b(?:100|fully|full|remote|remoto|work from home)\b", re.IGNORECASE)


def is_us_location(location: str, countries: list[str] | None = None) -> bool:
    if any(c.strip().lower() in {"united states", "usa", "us"} for c in countries or []):
        return True
    return bool(_US_CODE.search(location) or _US_NAME.search(location))


def names_latin_america(location: str, countries: list[str] | None = None) -> bool:
    """Whether the role is open to the region, not just to one country in it."""
    if _LATAM_REGION.search(location):
        return True
    listed = {c.strip().lower() for c in countries or []}
    return len(listed & _LATAM_COUNTRIES) >= _MIN_COUNTRIES_FOR_REGION


def names_no_place(location: str) -> bool:
    """True for "", "Remote" or "Remote (Worldwide)"; False for "Remote Spain"."""
    if _WORLDWIDE.search(location):
        return True
    return not re.search(r"[^\W\d_]", _REMOTE_FILLER.sub("", location))
