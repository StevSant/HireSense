"""Conservative extraction of explicit work-authorization statements from job text."""

from __future__ import annotations

import html
import re
from typing import Any

from pydantic import BaseModel


class WorkAuthorizationFacts(BaseModel):
    """Facts stated by a job posting; ``None`` means the posting is silent."""

    requires_existing_work_authorization: bool | None = None
    visa_sponsorship_available: bool | None = None


# "Sponsor" is also business vocabulary ("executive sponsor", "sponsor the exams"),
# so the verb only counts next to an immigration word.
_IMMIGRATION = r"(?:visas?|immigration|h-?1b|work permits?|green cards?)"
_CANNOT = r"(?:not|cannot|can't|don't|doesn't|won't|unable to|not able to)"
_NO_SPONSORSHIP = re.compile(
    # An export-control clause talks about licences, not visas.
    r"\b(?:no|without) (?:visa )?sponsorship\b(?! for an export)"
    r"|\b(?:visa )?sponsorship (?:is )?(?:not available|not offered|unavailable)\b"
    r"|\b(?:we|the company) (?:do(?:es)? not|cannot|can't|will not) sponsor\b"
    rf"|\b{_CANNOT} (?:currently )?(?:offer|provide) (?:{_IMMIGRATION} )?sponsorship\b"
    rf"|\b{_CANNOT} (?:currently )?sponsor (?:\w+ ){{0,4}}{_IMMIGRATION}\b"
    r"(?! for every)",
    re.IGNORECASE,
)
_SPONSORSHIP_AVAILABLE = re.compile(
    r"\b(?:visa |immigration )?sponsorship (?:is |may be )?(?:available|offered|provided)\b"
    r"|\bwe (?:offer|provide|can sponsor) (?:visa )?sponsorship\b"
    rf"|\b(?:able|happy|willing) to (?:offer|provide) {_IMMIGRATION} sponsorship\b"
    rf"|\bwe (?:do |can |will |also )?sponsor (?:\w+ ){{0,2}}{_IMMIGRATION}\b",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^<>]{0,500}>")
_EXISTING_AUTHORIZATION_REQUIRED = re.compile(
    r"\b(?:must|require(?:s|d)?|need(?:s|ed)? to) (?:be )?(?:currently |legally )?"
    r"authorized to work\b"
    r"|\b(?:must|require(?:s|d)?|need(?:s|ed)? to) have (?:current |existing )?"
    r"work authorization\b"
    r"|\bauthorized to work\b.{0,80}\bwithout (?:visa )?sponsorship\b",
    re.IGNORECASE,
)


def _plain_text(description: str) -> str:
    """Drop markup and typographic quotes, which otherwise split the phrases."""
    text = _TAG.sub(" ", html.unescape(html.unescape(description)))
    return " ".join(text.replace("\u2019", "'").split())


def extract_work_authorization_facts(description: str | None) -> WorkAuthorizationFacts:
    """Return only facts explicitly stated in a posting's description.

    The patterns deliberately avoid inferring policy from a location, a job
    title, or generic mentions of visas. A detected statement wins only when
    it is unambiguous; absent facts remain ``None`` for matching to treat as
    unknown.
    """
    text = _plain_text(description or "")
    no_sponsorship = bool(_NO_SPONSORSHIP.search(text))
    sponsorship_available = (
        False if no_sponsorship else True if _SPONSORSHIP_AVAILABLE.search(text) else None
    )
    return WorkAuthorizationFacts(
        requires_existing_work_authorization=(
            True if _EXISTING_AUTHORIZATION_REQUIRED.search(text) else None
        ),
        visa_sponsorship_available=sponsorship_available,
    )


def add_work_authorization_facts(normalized: dict[str, Any]) -> dict[str, Any]:
    """Enrich normalizer output without replacing source-provided boolean facts."""
    facts = extract_work_authorization_facts(str(normalized.get("description") or ""))
    result = dict(normalized)
    for field, inferred in facts.model_dump().items():
        if not isinstance(result.get(field), bool):
            result[field] = inferred
    return result
