from __future__ import annotations

import re

# Spellings beyond the lowercase country name itself.
_ALIASES = {
    "united states of america": "united states",
    "usa": "united states",
    "us": "united states",
    "u.s.": "united states",
    "uk": "united kingdom",
    "u.k.": "united kingdom",
    "great britain": "united kingdom",
    "england": "united kingdom",
    "scotland": "united kingdom",
    "uae": "united arab emirates",
    "czechia": "czech republic",
}
_COUNTRIES = (
    "argentina|australia|austria|belgium|brazil|bulgaria|canada|chile|china|colombia|costa rica|"
    "croatia|cyprus|czech republic|denmark|ecuador|egypt|estonia|finland|france|germany|greece|"
    "hong kong|hungary|india|indonesia|ireland|israel|italy|japan|kenya|latvia|lithuania|"
    "luxembourg|malaysia|malta|mexico|netherlands|new zealand|nigeria|norway|pakistan|peru|"
    "philippines|poland|portugal|qatar|romania|saudi arabia|serbia|singapore|slovakia|slovenia|"
    "south africa|south korea|spain|sweden|switzerland|taiwan|thailand|turkey|ukraine|"
    "united arab emirates|united kingdom|united states|uruguay|vietnam"
)
# Short codes are matched case-sensitively, so "join us" is not a place.
COUNTRY_PATTERN = (
    rf"(?:(?i:united states of america|great britain|england|scotland|czechia|{_COUNTRIES})\b"
    r"|(?:USA|US|UK|UAE)\b|U\.S\.|U\.K\.)"
)
_COUNTRY = re.compile(rf"\b{COUNTRY_PATTERN}")


def named_countries(text: str) -> frozenset[str]:
    """Countries a text names outright, under one spelling each."""
    found = (match.group().lower() for match in _COUNTRY.finditer(text))
    return frozenset(_ALIASES.get(name, name) for name in found)
