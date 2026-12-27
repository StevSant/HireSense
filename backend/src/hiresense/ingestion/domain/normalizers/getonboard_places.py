from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Region ids from the public /regions endpoint. The display name is in English
# because the API mixes languages ("Sudamérica", "Europe"). Only the regions next
# to the board's home market list their countries; any other region is kept by
# name, which still tells the location filter that the job is restricted.
_REGIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "south_america": (
        "South America",
        (
            "Argentina",
            "Bolivia",
            "Brazil",
            "Chile",
            "Colombia",
            "Ecuador",
            "Guyana",
            "Paraguay",
            "Peru",
            "Suriname",
            "Uruguay",
            "Venezuela",
        ),
    ),
    "central_america": (
        "Central America",
        (
            "Belize",
            "Costa Rica",
            "El Salvador",
            "Guatemala",
            "Honduras",
            "Nicaragua",
            "Panama",
        ),
    ),
    "north_america": ("North America", ("Canada", "Mexico", "United States")),
}
# Country ids are English slugs ("dominican_republic") except for these.
_COUNTRY_BY_IRREGULAR_ID = {
    "belgie": "Belgium",
    "brasil": "Brazil",
    "deutschland": "Germany",
    "espana": "Spain",
    "italia": "Italy",
}


@dataclass(frozen=True)
class GetOnBoardPlaces:
    """Where candidates for a remote job must live."""

    names: tuple[str, ...]
    """As the posting puts it, e.g. ``("Mexico", "South America")``."""
    countries: tuple[str, ...]
    """The same places with the known regions spelled out as countries."""


def _named_entries(attrs: dict[str, Any], key: str) -> list[tuple[str, str]]:
    """The (id, name) pairs under ``key``; entries the API did not expand have no name."""
    entries = (attrs.get(key) or {}).get("data") or []
    pairs = (
        (str(entry.get("id") or ""), ((entry.get("attributes") or {}).get("name") or "").strip())
        for entry in entries
    )
    return [(entry_id, name) for entry_id, name in pairs if name]


def _country_name(country_id: str) -> str:
    """The English name; the API's own names mix in Spanish ("Perú")."""
    return _COUNTRY_BY_IRREGULAR_ID.get(country_id, country_id.replace("_", " ").title())


def required_places(attrs: dict[str, Any]) -> GetOnBoardPlaces:
    """The countries and regions a ``remote_local`` job accepts candidates from.

    Their ``countries`` attribute only says "Remote"; the restriction is in
    ``location_tenants`` (countries) and ``location_regions``.
    """
    tenants = [
        _country_name(country_id) for country_id, _ in _named_entries(attrs, "location_tenants")
    ]
    regions = [
        _REGIONS.get(region_id, (name, (name,)))
        for region_id, name in _named_entries(attrs, "location_regions")
    ]
    members = [country for _, countries in regions for country in countries]
    return GetOnBoardPlaces(
        names=tuple(dict.fromkeys([*tenants, *(name for name, _ in regions)])),
        countries=tuple(dict.fromkeys([*tenants, *members])),
    )
