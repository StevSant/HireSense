from __future__ import annotations

from typing import Protocol


class BrowserDriver(Protocol):
    """The runner's only window onto a real browser.

    Kept behind a Protocol so the agent loop is testable without a browser,
    and so a headless/server-side driver can be dropped in later without
    touching the loop or the backend.
    """

    async def goto(self, url: str) -> None: ...

    async def html(self) -> str: ...

    async def url(self) -> str: ...

    async def title(self) -> str: ...

    async def fill(self, selector: str, value: str) -> None: ...

    async def options(self, selector: str) -> list[str]:
        """What a searchable dropdown offers; it lists them only while open."""
        ...

    async def choose(self, selector: str, value: str) -> None:
        """Pick the dropdown option that reads exactly `value`, or raise."""
        ...

    async def click(self, selector: str) -> None: ...

    async def upload(self, selector: str, path: str) -> None: ...

    async def text(self) -> str: ...

    async def challenge_present(self) -> bool:
        """True when a captcha challenge is on the page that HTML cannot show.

        `page.content()` serializes neither shadow roots nor cross-origin frame
        contents, so a widget rendered into either is invisible to the DOM
        serializer. The driver sits on the other side of that boundary and can
        see both, so it answers this question instead of the serializer.
        """
        ...

    async def describe_target(self, selector: str) -> dict:
        """What `selector` resolves to in the live page, right now.

        Returns ``{"count": n, "label": str | None, "field_type": str | None}``.
        `count` is how many elements the selector matches, using the same
        engine `fill`/`click` use; `label` and `field_type` describe the match
        and are only read when `count` is exactly 1. The loop compares them to
        what the serializer observed before it types or clicks anything.
        """
        ...

    async def control_detached(self, selector: str) -> bool:
        """True once `selector` matches nothing, within the confirm window.

        Called after a live submit click. The control leaving the DOM --
        navigation to a confirmation page, or the form being replaced -- is
        necessary but NOT sufficient evidence the submission landed: an SPA may
        swap it for a spinner and re-render the form. The loop follows up with
        its own settle-and-recheck. False (or an error) means it could not be
        confirmed, and the loop escalates.
        """
        ...

    async def close(self) -> None: ...
