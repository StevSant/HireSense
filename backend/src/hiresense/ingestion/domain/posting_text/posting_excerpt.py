from __future__ import annotations

import re

from hiresense.ingestion.domain.posting_text.plain_posting_text import plain_posting_text

# A line that opens the part of a posting describing the work or the person.
_ROLE_HEADING = re.compile(
    r"^[^\w\n]*(?:"
    r"(?:about )?(?:the|this) (?:role|job|position|team)|responsibilities|key responsibilities|"
    r"what you(?:['’]ll| will) (?:do|be doing)|in this role|the opportunity|"
    r"responsabilidades|funciones|sobre el (?:rol|puesto)"
    r")\b[^\n]{0,60}$",
    re.I | re.M,
)
_REQUIREMENTS_HEADING = re.compile(
    r"^[^\w\n]*(?:"
    r"(?:minimum |basic |required |preferred |job |key )?(?:requirements|qualifications)|"
    r"you (?:may|might) be a good fit|who you are|about you|"
    r"what (?:you(?:['’]ll| will)? (?:need|bring)|we(?:['’]re| are) looking for)|"
    r"you(?:['’]ll)? (?:have|bring)|we(?:['’]re| are) looking for|"
    r"(?:required |must.have )?skills|requisitos|perfil|qu[eé] buscamos|lo que buscamos"
    r")\b[^\n]{0,60}$",
    re.I | re.M,
)
_REQUIREMENTS_SHARE = 0.65
_GAP = "\n[...]\n"


def posting_excerpt(description: str, limit: int) -> str:
    """The part of a posting that says who it is for, within ``limit`` characters.

    Most postings open with a page about the company, so keeping the first N
    characters often dropped every requirement. When the text is too long this
    keeps the start of the role description and the start of the requirements.
    Without a recognizable requirements heading it keeps the beginning.
    """
    text = plain_posting_text(description)
    if len(text) <= limit:
        return text
    requirements = _REQUIREMENTS_HEADING.search(text)
    if requirements is None:
        role = _ROLE_HEADING.search(text)
        start = role.start() if role else 0
        return text[start : start + limit]
    needed = text[requirements.start() :][: int(limit * _REQUIREMENTS_SHARE)]
    role = _ROLE_HEADING.search(text, 0, requirements.start())
    start = role.start() if role else 0
    room = limit - len(needed) - len(_GAP)
    before = text[start : requirements.start()]
    if len(before) <= room:
        # Nothing to skip between the two parts: spend the rest on requirements.
        return text[start : start + limit]
    return f"{before[:room]}{_GAP}{needed}"
