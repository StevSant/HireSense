from __future__ import annotations

import re

from hiresense.ingestion.domain.iso_country_names import ISO_COUNTRY_NAMES

_REGIONAL_INDICATOR_A = 0x1F1E6
_FLAG = re.compile("[\U0001f1e6-\U0001f1ff]{2}")


def countries_from_flags(text: str) -> list[str]:
    """Countries whose flag emoji appear in the text, as in "🇨🇦 Canada and 🇨🇿 Czechia".

    A flag is its ISO code in special letters, which avoids matching long official
    names such as "Bolivia (Plurinational State of)".
    """
    codes = (
        "".join(chr(ord(letter) - _REGIONAL_INDICATOR_A + ord("A")) for letter in flag)
        for flag in _FLAG.findall(text)
    )
    return [ISO_COUNTRY_NAMES.get(code, code) for code in codes]
