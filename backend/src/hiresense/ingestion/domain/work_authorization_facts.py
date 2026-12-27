"""Conservative extraction of explicit work-authorization statements from job text."""

from __future__ import annotations

import html
import re
from typing import Any

from pydantic import BaseModel

from hiresense.ingestion.domain.job_geography import is_us_location
from hiresense.ingestion.domain.named_countries import COUNTRY_PATTERN, named_countries


class WorkAuthorizationFacts(BaseModel):
    """Facts stated by a job posting; ``None`` means the posting is silent."""

    requires_existing_work_authorization: bool | None = None
    visa_sponsorship_available: bool | None = None


# "Sponsor" is also business vocabulary ("executive sponsor", "sponsor the exams"),
# so the verb only counts next to an immigration word.
_IMMIGRATION = r"(?:visas?|immigration|h-?1b|work permits?|green cards?)"
_NEGATION = r"(?:no|not|without|cannot|unable|never|\w+n't)"
# Words that turn a negation into something other than a refusal: "not limited
# to", "cannot guarantee", "not sure if", "no matter".
_NOT_A_REFUSAL = r"(?:limited|only|guarantee\w*|sure|if|whether|worry|hesitate|matter)"
_GAP = rf"(?: (?!{_NOT_A_REFUSAL}\b)[\w/-]+)"
_ANSWERED = re.compile(
    r"\bsponsorship\b[^.!?:\n]{0,40}[?:][\s-]*"
    r"(?:(?P<no>no|not|none|unavailable)|(?P<yes>yes|available))\b",
    re.IGNORECASE,
)
# Each of these is applied to one sentence at a time.
_REFUSAL = re.compile(
    rf"\b{_NEGATION}{_GAP}{{0,8}} (?:{_IMMIGRATION} sponsorship|"
    rf"sponsor(?:ing|ed)?(?: [\w-]+){{0,4}} {_IMMIGRATION})\b(?! for (?:every|all)\b)"
    # An export-control clause talks about licences, not visas.
    r"|\b(?:no|without) sponsorship\b(?! for an export)"
    rf"|\b{_NEGATION}(?: \w+){{0,3}} (?:offer|provide)(?: any)? sponsorship\b"
    r"|\b(?:we|the company) (?:do not|does not|don't|cannot|can't|will not|won't) sponsor\b"
    r"(?! (?:[\w-]+ ){0,4}for (?:every|all)\b)"
    r"|\bsponsorship\b(?: (?!but\b|and\b|available\b|offered\b|provided\b)\w+){0,6} "
    r"(?:unavailable|(?:not|\w+n't)(?! (?:guaranteed|required|needed|limited)))\b",
    re.IGNORECASE,
)
_OFFER = re.compile(
    r"\b(?:visa |immigration )?sponsorship (?:is |may be )?(?:available|offered|provided)\b"
    r"|\bwe (?:offer|provide|can sponsor) (?:visa )?sponsorship\b"
    rf"|\b(?:able|happy|willing) to (?:offer|provide) {_IMMIGRATION} sponsorship\b"
    rf"|\bwe (?:do |can |will |also )?sponsor (?:\w+ ){{0,2}}{_IMMIGRATION}\b",
    re.IGNORECASE,
)
# "... to Germany", "... for Germany, Austria and the Netherlands"
_OFFER_COUNTRIES = re.compile(
    rf" (?:only )?(?:to|for|in|within) (?:the )?{COUNTRY_PATTERN}"
    rf"(?:(?:,? (?:and|or) |, |/)(?:the )?{COUNTRY_PATTERN})*"
)
_NEGATED = re.compile(rf"\b{_NEGATION}\b", re.IGNORECASE)
_REASSURANCE = re.compile(r"\b(?:don't worry|no problem|no matter)\b", re.IGNORECASE)
_CONDITION = re.compile(r"\b(?:if|whether|unless|when)\b[^,]*$", re.IGNORECASE)
_BLOCK_TAG = re.compile(r"</?(?:p|li|ul|ol|br|div|h[1-6]|tr)\b[^<>]{0,500}>", re.IGNORECASE)
# A line break inside a sentence is only wrapping; one before a capital or a
# bullet starts something new.
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[^a-z\s])|\n\s*(?=[^a-z\s])")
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
    text = html.unescape(html.unescape(description))
    text = _TAG.sub(" ", _BLOCK_TAG.sub("\n", text)).replace("\u2019", "'")
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def _sponsorship(text: str, job_countries: frozenset[str]) -> bool | None:
    """Whether the posting sponsors visas; a refusal anywhere outranks an offer.

    An offer limited to some countries counts unless the job is clearly in others.
    """
    answers = list(_ANSWERED.finditer(text))
    if any(answer.group("no") for answer in answers):
        return False
    offered = any(answer.group("yes") for answer in answers)
    for raw in _SENTENCE_END.split(text):
        if "sponsor" not in raw.lower():
            continue
        sentence = " ".join(raw.split())
        if _REFUSAL.search(sentence):
            return False
        offered = offered or _is_offer(sentence, job_countries)
    return True if offered else None


def _is_offer(sentence: str, job_countries: frozenset[str]) -> bool:
    """An offer that covers the job, with no earlier negation or hanging condition."""
    offer = _OFFER.search(sentence)
    if offer is None:
        return False
    limit = _OFFER_COUNTRIES.match(sentence, offer.end())
    if limit and job_countries and not named_countries(limit.group()) & job_countries:
        return False
    before = _REASSURANCE.sub("", sentence[: offer.start()])
    return not _NEGATED.search(before) and not _CONDITION.search(before)


def _job_countries(location: str, countries: list[str]) -> frozenset[str]:
    """Countries the job is known to be in; empty when the posting does not say."""
    named = named_countries("; ".join([location, *countries]))
    return named | {"united states"} if is_us_location(location, countries) else named


def extract_work_authorization_facts(
    description: str | None, location: str = "", countries: list[str] | None = None
) -> WorkAuthorizationFacts:
    """Return only facts explicitly stated in a posting's description.

    The patterns deliberately avoid inferring policy from a location, a job
    title, or generic mentions of visas. The location only rules out an offer
    that the posting itself limits to other countries. A detected statement wins only when
    it is unambiguous; absent facts remain ``None`` for matching to treat as
    unknown.
    """
    text = _plain_text(description or "")
    return WorkAuthorizationFacts(
        requires_existing_work_authorization=(
            True if _EXISTING_AUTHORIZATION_REQUIRED.search(text.replace("\n", " ")) else None
        ),
        visa_sponsorship_available=_sponsorship(text, _job_countries(location, countries or [])),
    )


def add_work_authorization_facts(normalized: dict[str, Any]) -> dict[str, Any]:
    """Enrich normalizer output without replacing source-provided boolean facts."""
    facts = extract_work_authorization_facts(
        str(normalized.get("description") or ""),
        location=str(normalized.get("location") or ""),
        countries=normalized.get("countries"),
    )
    result = dict(normalized)
    for field, inferred in facts.model_dump().items():
        if not isinstance(result.get(field), bool):
            result[field] = inferred
    return result
