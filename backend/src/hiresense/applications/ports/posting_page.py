from __future__ import annotations

from typing import Protocol


class PostingPagePort(Protocol):
    async def fetch(self, url: str) -> str:
        """The HTML behind a public http(s) URL.

        Raises ``ValidationError`` with a candidate-readable message when the
        page cannot be read (private address, login wall, not HTML, …).
        """
        ...
