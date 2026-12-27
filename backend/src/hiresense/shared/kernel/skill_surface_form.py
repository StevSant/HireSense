from __future__ import annotations

import re

# The closing one is optional: splitting a CV line on commas leaves "AWS (EC2".
_PARENTHETICAL_RE = re.compile(r"\([^)]*(?:\)|$)")
_WHITESPACE_RE = re.compile(r"\s+")
# Punctuation we trim from the ends of a token, but never from the middle
# (so "node.js" and "c++" keep their internal characters). A dot is only trimmed
# from the right: a leading one is part of the name (".net").
_LEADING_PUNCT = " \t\r\n,;:/|-"
_TRAILING_PUNCT = _LEADING_PUNCT + "."


def skill_surface_form(raw: str) -> str:
    """Lowercase a skill and drop its qualifiers ("Python (primary)" -> "python").

    Trims edge punctuation and collapses whitespace, but keeps the spelling as
    written. Use ``normalize_skill`` to also resolve aliases.
    """
    text = _PARENTHETICAL_RE.sub(" ", raw or "").lower()
    collapsed = _WHITESPACE_RE.sub(" ", text)
    return collapsed.lstrip(_LEADING_PUNCT).rstrip(_TRAILING_PUNCT)
