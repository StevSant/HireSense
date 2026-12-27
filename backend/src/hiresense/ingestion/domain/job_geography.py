"""Conservative geography checks over free-text job locations."""

from __future__ import annotations

import re

_US_STATES = (
    "AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|"
    "NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC"
)
# Codes are matched case-sensitively, so "join us" and "in" are not places.
_US_CODE = re.compile(r"\b(?:US|USA|U\.S\.A?\.?)(?!\w)")
_STATE_CODE = re.compile(rf",\s*(?:{_US_STATES})\b")
_US_NAME = re.compile(
    r"\b(?:united states|bay area|nyc|new york|san francisco|seattle|boston|austin|chicago|"
    r"los angeles|denver|atlanta|miami|san diego|dallas|houston|philadelphia|brooklyn|"
    r"palo alto|mountain view|menlo park|sunnyvale|"
    r"alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|hawaii|"
    r"idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
    r"michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
    r"new mexico|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|"
    r"south carolina|south dakota|tennessee|texas|utah|vermont|virginia|wisconsin|wyoming)\b",
    re.IGNORECASE,
)
# Many state codes are also country codes ("Berlin, DE", "Toronto, CA"), so a
# code does not count next to a well-known city or province abroad.
_ABROAD = re.compile(
    r"\b(?:toronto|vancouver|montr[eé]al|ottawa|calgary|waterloo|BC|ON|QC|AB|"
    r"berlin|munich|m[uü]nchen|hamburg|cologne|k[oö]ln|frankfurt|stuttgart|"
    r"bangalore|bengaluru|hyderabad|pune|mumbai|delhi|gurgaon|gurugram|noida|chennai|kolkata|"
    r"bogot[aá]|medell[ií]n|cali|barranquilla|buenos aires|c[oó]rdoba|rosario|mendoza|"
    r"tel aviv|haifa|jerusalem|herzliya|casablanca|rabat|jakarta|bandung|tunis)\b",
    re.IGNORECASE,
)
_US_COUNTRY_NAMES = frozenset({"united states", "united states of america", "usa", "us"})
_SEGMENT = re.compile(r"[;|/\n]|\bor\b")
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
_REMOTE_FILLER = re.compile(
    r"\b(?:fully|full|remote|remoto|work from home|worldwide|globally|global|"
    r"anywhere(?: in the world)?)\b",
    re.IGNORECASE,
)
_ONLY = re.compile(r"(\w+)[ -]only\b", re.IGNORECASE)


def is_us_location(location: str, countries: list[str] | None = None) -> bool:
    """Whether a role is in the US; a stated country list settles it."""
    if countries:
        return any(c.strip().lower() in _US_COUNTRY_NAMES for c in countries)
    if _US_CODE.search(location) or _US_NAME.search(location):
        return True
    return any(
        _STATE_CODE.search(segment) and not _ABROAD.search(segment)
        for segment in _SEGMENT.split(location)
    )


def is_latin_american_country(country: str) -> bool:
    return country.strip().lower() in _LATAM_COUNTRIES


def names_latin_america(location: str, countries: list[str] | None = None) -> bool:
    """Whether the role is open to the region, not just to one country in it."""
    if _LATAM_REGION.search(location):
        lock = _ONLY.search(location)
        return lock is None or lock.group(1).lower() in {"latam", "america", "americas"}
    listed = {c.strip().lower() for c in countries or []}
    return len(listed & _LATAM_COUNTRIES) >= _MIN_COUNTRIES_FOR_REGION


def names_no_place(location: str) -> bool:
    """True for "", "Remote" or "Remote (Worldwide)"; False for "Anywhere in the US"."""
    return not re.search(r"[^\W\d_]", _REMOTE_FILLER.sub("", location))
