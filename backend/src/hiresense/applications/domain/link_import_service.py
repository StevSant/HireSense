from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit

from hiresense.applications.domain.posting_draft import PostingDraft
from hiresense.applications.domain.posting_extractor import extract_posting
from hiresense.applications.ports import PostingPagePort
from hiresense.shared.kernel.exceptions import ValidationError

_TRACKING_PREFIXES = ("utm_",)
_TRACKING_PARAMS = {"gclid", "fbclid", "ref", "refid", "trackingid", "trk", "gh_src"}
# Below this the page gave us a shell (login wall, JavaScript-only app).
_MIN_USEFUL_DESCRIPTION = 80


def canonical_url(url: str) -> str:
    """A posting's identity: its link without fragment or tracking noise."""
    url = url.strip()
    try:
        parts = urlsplit(url)
    except ValueError:  # stored links are free text; one bad one must not break the lookup
        return url
    query = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS and not key.lower().startswith(_TRACKING_PREFIXES)
    )
    host = parts.netloc.lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}?{urlencode(query)}"


class LinkImportService:
    """Turns a job link into a draft application the candidate can review."""

    def __init__(self, *, pages: PostingPagePort, tracking_service: Any) -> None:
        self._pages = pages
        self._tracking = tracking_service

    async def draft_from_url(self, url: str) -> PostingDraft:
        url = url.strip()
        existing = await asyncio.to_thread(self._find_existing, url)
        if existing is not None:
            return PostingDraft(
                url=url,
                title=existing.title,
                company=existing.company,
                existing_application_id=existing.id,
            )
        html = await self._pages.fetch(url)
        draft = await asyncio.to_thread(extract_posting, html, url)
        if not draft.company and len(draft.description) < _MIN_USEFUL_DESCRIPTION:
            raise ValidationError(
                "That page doesn't expose the job details (it may need a login). "
                "Paste the description instead."
            )
        return draft

    def _find_existing(self, url: str) -> Any | None:
        wanted = canonical_url(url)
        return next(
            (app for app in self._tracking.list() if app.url and canonical_url(app.url) == wanted),
            None,
        )
