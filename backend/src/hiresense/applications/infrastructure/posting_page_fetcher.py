from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin

import httpx

from hiresense.ingestion.domain import is_safe_probe_url
from hiresense.shared.kernel.exceptions import ValidationError

logger = logging.getLogger(__name__)

_REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
_HTML_TYPES = ("text/html", "application/xhtml+xml")


class PostingPageFetcher:
    """Reads one public web page on the candidate's behalf.

    The URL is user input fetched by the server, so every hop — including each
    redirect target — must pass the SSRF guard, and the body and total time are capped.
    """

    def __init__(
        self,
        *,
        http_client: Any,
        user_agent: str,
        max_bytes: int,
        timeout_seconds: float,
        max_redirects: int = 5,
        url_guard: Callable[[str], bool] = is_safe_probe_url,
    ) -> None:
        self._http = http_client
        self._max_bytes = max_bytes
        self._timeout_seconds = timeout_seconds
        self._max_redirects = max_redirects
        self._url_guard = url_guard
        self._headers = {
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        if user_agent:
            self._headers["User-Agent"] = user_agent

    async def fetch(self, url: str) -> str:
        try:
            async with asyncio.timeout(self._timeout_seconds):
                return await self._fetch(url)
        except (httpx.HTTPError, httpx.InvalidURL, TimeoutError) as exc:
            logger.warning("Link import failed: %s", type(exc).__name__)
            raise ValidationError(
                "Couldn't reach that page. Check the link, or paste the description instead."
            ) from exc

    async def _fetch(self, url: str) -> str:
        current = url
        for _ in range(self._max_redirects + 1):
            # DNS resolution inside the guard is blocking — offload it.
            if not await asyncio.to_thread(self._url_guard, current):
                raise ValidationError("That link isn't a public web address.")
            async with self._http.stream(
                "GET", current, follow_redirects=False, headers=self._headers
            ) as response:
                location = response.headers.get("location")
                if response.status_code in _REDIRECT_STATUS and location:
                    try:
                        current = urljoin(current, location)
                    except ValueError as exc:
                        raise ValidationError("That link redirects to an invalid address.") from exc
                    continue
                if response.status_code in (404, 410):
                    raise ValidationError("That posting no longer exists.")
                if response.status_code >= 400:
                    raise ValidationError(
                        "That site refused to show the page. Paste the description instead."
                    )
                if not response.headers.get("content-type", "").startswith(_HTML_TYPES):
                    raise ValidationError("That link isn't a web page.")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) >= self._max_bytes:
                        break
                encoding = response.charset_encoding or "utf-8"
                try:
                    return bytes(body[: self._max_bytes]).decode(encoding, errors="replace")
                except LookupError:  # the server named an encoding Python doesn't know
                    return bytes(body[: self._max_bytes]).decode("utf-8", errors="replace")
        raise ValidationError("That link redirects too many times.")
