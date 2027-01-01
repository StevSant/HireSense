from __future__ import annotations

import logging
from typing import Any

from hiresense.runner.challenge_probe_error import ChallengeProbeError

# The detection rules live in one place. Importing them (rather than copying)
# is what stops the two detectors drifting apart -- they answer the same
# question about the same page, just from opposite sides of the HTML dump.
from hiresense.runner.dom_serializer import (
    CAPTCHA_FRAME_HOSTS,
    CAPTCHA_WIDGET_SELECTOR,
    CHALLENGE_FRAME_PATHS,
    INTERACTIVE_FRAME_SIZES,
    PASSIVE_FRAME_MAX_PX,
    TURNSTILE_FRAME_PATH,
    UNRENDERED_TURNSTILE_SELECTOR,
)
from hiresense.runner.live_html_script import LIVE_HTML_SCRIPT
from hiresense.runner.target_fingerprint_script import TARGET_FINGERPRINT_SCRIPT

logger = logging.getLogger(__name__)


class PlaywrightDriver:
    """Drives the candidate's own Chrome over the DevTools Protocol.

    Connecting to a real, already-signed-in browser rather than launching a
    fresh headless one is the whole point: board sessions stay authenticated,
    the fingerprint is a genuine human's, and file uploads work.

    Playwright is imported lazily so the backend image and CI never need it.
    Install it with `uv sync --extra agent && uv run playwright install chromium`.
    """

    def __init__(
        self, cdp_url: str, *, challenge_settle_ms: int, submit_confirm_ms: int, options_ms: int
    ) -> None:
        self._cdp_url = cdp_url
        self._challenge_settle_ms = challenge_settle_ms
        self._submit_confirm_ms = submit_confirm_ms
        self._options_ms = options_ms
        self._playwright: Any = None
        self._browser: Any = None
        self._page: Any = None

    async def start(self) -> None:
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:  # pragma: no cover - environment-dependent
            raise RuntimeError(
                "Playwright is not installed. Run: uv sync --extra agent "
                "&& uv run playwright install chromium"
            ) from exc

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.connect_over_cdp(self._cdp_url)
        context = (
            self._browser.contexts[0]
            if self._browser.contexts
            else await self._browser.new_context()
        )
        self._page = await context.new_page()

    async def goto(self, url: str) -> None:
        await self._page.goto(url, wait_until="domcontentloaded")

    async def html(self) -> str:
        return await self._page.evaluate(LIVE_HTML_SCRIPT)

    async def url(self) -> str:
        return self._page.url

    async def title(self) -> str:
        return await self._page.title()

    async def fill(self, selector: str, value: str) -> None:
        await self._page.fill(selector, value)

    async def click(self, selector: str) -> None:
        await self._page.click(selector)

    async def upload(self, selector: str, path: str) -> None:
        await self._page.set_input_files(selector, path)

    async def options(self, selector: str) -> list[str]:
        """The options a searchable dropdown offers, which it only lists when open."""
        try:
            return await self._open_options(selector)
        finally:
            await self._page.press(selector, "Escape")

    async def choose(self, selector: str, value: str) -> None:
        """Pick the option that reads exactly `value`, never the nearest one."""
        if await self._page.locator(selector).evaluate("(el) => el.tagName") == "SELECT":
            await self._page.select_option(selector, label=value, timeout=self._options_ms)
            return
        shown = await self._open_options(selector)
        if shown.count(value) != 1:
            await self._page.press(selector, "Escape")
            raise ValueError(f"{shown.count(value)} options read {value!r}")
        await self._listed(await self._listbox_id(selector)).nth(shown.index(value)).click()

    async def _open_options(self, selector: str) -> list[str]:
        # The keyboard, because a widget may cover its input with its own text.
        await self._page.press(selector, "ArrowDown")
        listbox_id = await self._listbox_id(selector)
        if not listbox_id:
            return []
        listed = self._listed(listbox_id)
        try:
            await listed.first.wait_for(timeout=self._options_ms)
        except Exception:  # noqa: BLE001 - a list that never loads has no options to offer
            logger.info("runner: %r listed no options", selector)
            return []
        return [" ".join(text.split()) for text in await listed.all_inner_texts()]

    async def _listbox_id(self, selector: str) -> str | None:
        locator = self._page.locator(selector)
        return await locator.get_attribute("aria-controls") or await locator.get_attribute(
            "aria-owns"
        )

    def _listed(self, listbox_id: str | None) -> Any:
        return self._page.locator(f'[id="{listbox_id}"] [role="option"]')

    async def text(self) -> str:
        return await self._page.inner_text("body")

    async def describe_target(self, selector: str) -> dict:
        """Resolve `selector` with the engine `fill`/`click` use and describe it.

        Errors propagate: the loop treats "could not resolve" as a reason to
        escalate, never as a pass.
        """
        locator = self._page.locator(selector)
        count = await locator.count()
        if count != 1:
            return {"count": count, "label": None, "field_type": None}
        facts = await locator.evaluate(TARGET_FINGERPRINT_SCRIPT)
        return {
            "count": count,
            "label": str(facts.get("label") or ""),
            "field_type": str(facts.get("field_type") or ""),
        }

    async def challenge_present(self) -> bool:
        """Look where the serialized HTML cannot: frames and shadow roots.

        Closes the gap the DOM serializer documents. `page.frames` enumerates
        cross-origin children, and a Playwright locator pierces open shadow
        roots, so a widget rendered by `grecaptcha.render()` into a custom
        element is still found.

        Cloudflare Turnstile is decided here and only here, from rendered
        geometry: its mode is not in the DOM and its frame URL is the same in
        every mode (see `dom_serializer.TURNSTILE_WIDGET_CLASS`). The probe
        first waits for Turnstile containers to render, then treats a visible
        container or a Turnstile frame larger than a parked pixel as a
        challenge.

        Raises ChallengeProbeError when it cannot tell -- including when a
        Turnstile container never renders within the settle window. The caller
        escalates on that: "unknown" must never be reported to the server as
        "no challenge".
        """
        try:
            await self._settle_turnstile()
            main = self._page.main_frame
            for frame in self._page.frames:
                # The host rules describe EMBEDDED frames. Applying them to the
                # page's own URL would flag a form whose query string merely
                # mentions a captcha path.
                if frame is main:
                    continue
                src = (frame.url or "").casefold()
                if not any(host in src for host in CAPTCHA_FRAME_HOSTS):
                    continue
                if TURNSTILE_FRAME_PATH in src:
                    if await self._frame_is_shown(frame):
                        return True
                    continue
                if any(path in src for path in CHALLENGE_FRAME_PATHS):
                    return True
                if any(size in src for size in INTERACTIVE_FRAME_SIZES):
                    return True

            # One round trip, no cap: `visible=true` filters inside the browser,
            # so there is no index ceiling to silently miss a widget behind and
            # no staleness window between counting and checking.
            return bool(
                await self._page.locator(f"{CAPTCHA_WIDGET_SELECTOR} >> visible=true").count()
            )
        except Exception as exc:  # noqa: BLE001 - re-raised as a typed probe failure
            raise ChallengeProbeError("could not determine whether a challenge is present") from exc

    async def control_detached(self, selector: str) -> bool:
        """Wait up to the confirm window for `selector` to match nothing.

        A timeout or any other failure answers False: "could not confirm" must
        reach the loop as doubt, never as a landed submission.
        """
        try:
            await self._page.locator(selector).first.wait_for(
                state="detached", timeout=self._submit_confirm_ms
            )
        except Exception:  # noqa: BLE001 - unconfirmed is reported as not landed
            logger.info("runner: submit control %r still present after submit", selector)
            return False
        return True

    async def _settle_turnstile(self) -> None:
        """Wait for every Turnstile container to be rendered into.

        `goto` returns at DOMContentLoaded, before Turnstile's async script has
        drawn anything, and an unrendered container is 0px tall in every mode.
        Judging it then would report "no challenge" for a widget about to ask
        for a click. A container still empty after the settle window raises (via
        Playwright's timeout), which the caller turns into an escalation.
        """
        pending = self._page.locator(UNRENDERED_TURNSTILE_SELECTOR)
        if await pending.count() == 0:
            return
        await pending.first.wait_for(state="detached", timeout=self._challenge_settle_ms)

    @staticmethod
    async def _frame_is_shown(frame: Any) -> bool:
        """True when a frame occupies more than a parked passive pixel.

        Errors propagate to the caller, which reports them as "could not tell".
        """
        element = await frame.frame_element()
        box = await element.bounding_box()
        if box is None:
            return False
        return box["width"] > PASSIVE_FRAME_MAX_PX and box["height"] > PASSIVE_FRAME_MAX_PX

    async def close(self) -> None:
        if self._page is not None:
            await self._page.close()
        if self._browser is not None:
            await self._browser.close()
        if self._playwright is not None:
            await self._playwright.stop()
