from __future__ import annotations

import re
from typing import Any

# What a question must mention, and must not, for a yes/no profile value to
# answer it. A near miss goes to the candidate: "Do you need help relocating?"
# is not "Are you willing to relocate?".
_YES_NO_TOPICS = {
    "requires_visa_sponsorship": (
        re.compile(r"sponsor|patrocin|requir\w* .*\bvisa", re.IGNORECASE),
        re.compile(
            r"(are|is) (you|the candidate) .*(authori[sz]ed|eligible|permitted)|right to work|"
            r"(ever|previously|already|currently) (been |being )?sponsor",
            re.IGNORECASE,
        ),
    ),
    "willing_to_relocate": (
        re.compile(r"relocat|reubic|mudar", re.IGNORECASE),
        re.compile(r"assist|support|package|help|\bneed|requir|ayuda|necesit", re.IGNORECASE),
    ),
}
# These turn a question around, so yes and no swap meaning.
_REVERSED = re.compile(r"\b(without|not|unable|unwilling|cannot|sin|no)\b|n't\b", re.IGNORECASE)
_YES = re.compile(r"^(yes|s[ií])\b", re.IGNORECASE)
_NO = re.compile(r"^no\b", re.IGNORECASE)
_PLACE = re.compile(
    r"\b(country|city|location|located|based|reside|residence|live|pa[ií]s|ciudad)\b",
    re.IGNORECASE,
)


def choice_is_supported(label: str, option: str, key: str, prefill: dict[str, Any]) -> bool:
    """True when the profile value under `key` answers this question with this option.

    Decided by rule, not by the model's word: naming a profile key proves
    nothing unless the question is about it and the option agrees with it.
    """
    known = prefill.get(key)
    if key in _YES_NO_TOPICS and isinstance(known, bool):
        about, not_about = _YES_NO_TOPICS[key]
        if not about.search(label) or not_about.search(label) or _REVERSED.search(label):
            return False
        return (_YES if known else _NO).match(option.strip()) is not None
    if key == "location" and isinstance(known, str):
        place = " ".join(re.findall(r"\w+", option.casefold()))
        home = " ".join(re.findall(r"\w+", known.casefold()))
        return bool(_PLACE.search(label) and place) and f" {place} " in f" {home} "
    return False
