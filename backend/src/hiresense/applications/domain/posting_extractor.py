from __future__ import annotations

import html as html_lib
import json
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

from hiresense.applications.domain.posting_draft import PostingDraft
from hiresense.ingestion.domain.html_stripper import strip_html
from hiresense.shared.kernel import as_utc

_MAX_FIELD = 255
_MAX_DESCRIPTION = 50_000
# Page chrome that would otherwise be pasted into the job description.
_CHROME_TAGS = ("script", "style", "noscript", "nav", "header", "footer", "form", "svg")


def extract_posting(html: str, url: str) -> PostingDraft:
    """Read a job posting out of a web page.

    Prefers the schema.org ``JobPosting`` block that ATSs and boards publish for
    search engines — it is structured and complete — and only then falls back
    to the page's own title and text.
    """
    soup = BeautifulSoup(html, "html.parser")
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    posting = next(_job_postings(soup), None)
    if posting is not None:
        return PostingDraft(
            url=url,
            source=host or None,
            title=_text(posting.get("title"))[:_MAX_FIELD],
            company=_name(posting.get("hiringOrganization"))[:_MAX_FIELD],
            # Some publishers escape the HTML once more inside the JSON string.
            description=strip_html(html_lib.unescape(_text(posting.get("description"))))[
                :_MAX_DESCRIPTION
            ],
            location=_location(posting) or None,
            remote_modality="remote" if _is_remote(posting) else None,
            salary_range=_salary(posting.get("baseSalary")),
            posted_date=_date(posting.get("datePosted")),
        )
    return PostingDraft(
        url=url,
        source=host or None,
        title=_page_title(soup)[:_MAX_FIELD],
        description=_page_text(soup)[:_MAX_DESCRIPTION],
    )


def _job_postings(soup: BeautifulSoup) -> Iterator[dict[str, Any]]:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            # strict=False: raw newlines inside description strings are common.
            data = json.loads(script.get_text(), strict=False)
        except ValueError:
            continue
        for node in _nodes(data):
            types = node.get("@type")
            if types == "JobPosting" or (isinstance(types, list) and "JobPosting" in types):
                yield node


def _nodes(data: Any) -> Iterator[dict[str, Any]]:
    if isinstance(data, list):
        for entry in data:
            yield from _nodes(entry)
    elif isinstance(data, dict):
        yield data
        graph = data.get("@graph")
        if isinstance(graph, list):
            yield from _nodes(graph)


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _name(value: Any) -> str:
    """A schema.org value that is either plain text or a named thing."""
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        value = value.get("name")
    return html_lib.unescape(_text(value))


def _is_remote(posting: dict[str, Any]) -> bool:
    kind = posting.get("jobLocationType")
    kinds = kind if isinstance(kind, list) else [kind]
    return any(_text(k).upper() == "TELECOMMUTE" for k in kinds)


def _location(posting: dict[str, Any]) -> str:
    raw = posting.get("jobLocation")
    places = raw if isinstance(raw, list) else [raw]
    labels: list[str] = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else place
        if isinstance(address, dict):
            parts = [
                _name(address.get(key))
                for key in ("addressLocality", "addressRegion", "addressCountry")
            ]
            label = ", ".join(dict.fromkeys(part for part in parts if part))
        else:
            label = _text(address)
        if label and label not in labels:
            labels.append(label)
    return "; ".join(labels)


def _salary(raw: Any) -> str | None:
    if not isinstance(raw, dict):
        return None
    currency = _text(raw.get("currency"))
    value = raw.get("value")
    unit = ""
    if isinstance(value, dict):
        unit = _text(value.get("unitText")).lower()
        low, high = _amount(value.get("minValue")), _amount(value.get("maxValue"))
        exact = _amount(value.get("value"))
        amounts = [a for a in (low, high) if a] or [a for a in (exact,) if a]
    else:
        amounts = [a for a in (_amount(value),) if a]
    if not amounts:
        return None
    label = "–".join(dict.fromkeys(amounts))
    return f"{currency} {label}".strip() + (f" / {unit}" if unit else "")


def _amount(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 < number < 1e12:  # also rejects NaN / infinity
        return None
    return f"{number:,.0f}" if number.is_integer() else f"{number:,.2f}"


def _date(value: Any) -> datetime | None:
    try:
        return as_utc(datetime.fromisoformat(_text(value)))
    except ValueError:
        return None


def _page_title(soup: BeautifulSoup) -> str:
    tag = soup.find("meta", property="og:title")
    content = tag.get("content") if isinstance(tag, Tag) else None
    if isinstance(content, str) and content.strip():
        return content.strip()
    for name in ("h1", "title"):
        found = soup.find(name)
        if isinstance(found, Tag) and found.get_text(strip=True):
            return found.get_text(" ", strip=True)
    return ""


def _page_text(soup: BeautifulSoup) -> str:
    for tag in soup.find_all(_CHROME_TAGS):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup.body
    return strip_html(str(body)) if body is not None else ""
