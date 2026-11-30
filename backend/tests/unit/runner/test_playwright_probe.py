"""The real PlaywrightDriver challenge probe, against a headless browser.

Opt-in, like the `pgvector` suite: these drive an actual Chromium, so the
default `uv run python -m pytest` stays fast and browser-free.

    uv sync --extra agent && uv run playwright install chromium
    uv run python -m pytest -m playwright

Every page here is synthetic (`page.set_content`). Nothing navigates to a real
job board -- the hardening spec forbids tests touching real employer pages.

These exist because the probe's own rules (frame hosts/paths/sizes, the widget
selector, visibility) previously had no coverage at all: the loop-level tests
used a fake driver returning a canned bool, so mutating the probe broke nothing.
"""

import pytest

from hiresense.runner.challenge_probe_error import ChallengeProbeError
from hiresense.runner.playwright_driver import PlaywrightDriver

pytestmark = pytest.mark.playwright


class _Driver(PlaywrightDriver):
    """PlaywrightDriver with a Page injected, bypassing CDP connect."""

    def __init__(self, page):
        self._page = page
        self._challenge_settle_ms = 3000
        self._submit_confirm_ms = 1000


@pytest.fixture()
async def page():
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        # Serve the captcha frames locally. The probe reads `frame.url`, so the
        # URL still has to look real, but nothing may actually leave the machine:
        # a test that reaches a third-party endpoint is flaky by construction
        # (one of these genuinely failed to load and reported
        # `chrome-error://chromewebdata/` instead of its URL).
        async def _stub(route):
            await route.fulfill(status=200, content_type="text/html", body="<html></html>")

        for pattern in ("**/recaptcha/**", "**/hcaptcha**", "**/arkoselabs**", "**/turnstile**"):
            await page.route(pattern, _stub)

        yield page
        await browser.close()


async def _probe(page, html: str) -> bool:
    await page.set_content(html)
    return await _Driver(page).challenge_present()


# --- must NOT block ------------------------------------------------------


async def test_clean_form_reports_no_challenge(page):
    html = '<form><input id="email" required /><button type="submit">Apply</button></form>'
    assert await _probe(page, html) is False


async def test_invisible_widget_is_not_a_challenge(page):
    """The exact shape a reCAPTCHA-protected posting carries. The probe must
    mirror the serializer here -- an earlier version dropped this exclusion and
    would have re-escalated every such posting."""
    html = (
        '<div class="g-recaptcha" data-size="invisible" style="width:256px;height:60px">badge</div>'
    )
    assert await _probe(page, html) is False


async def test_hidden_widget_is_not_a_challenge(page):
    html = '<div class="g-recaptcha" data-sitekey="k" style="display:none">x</div>'
    assert await _probe(page, html) is False


async def test_token_textarea_is_not_a_challenge(page):
    html = '<textarea class="g-recaptcha-response"></textarea>'
    assert await _probe(page, html) is False


# --- must block ----------------------------------------------------------


async def test_visible_widget_blocks(page):
    html = '<div class="g-recaptcha" data-sitekey="k" style="width:300px;height:78px">x</div>'
    assert await _probe(page, html) is True


async def test_widget_in_an_open_shadow_root_blocks(page):
    """The gap this probe exists to close: invisible to page.content()."""
    await page.set_content("<div id=host></div>")
    await page.evaluate(
        """() => {
            const root = document.getElementById("host").attachShadow({mode: "open"});
            const widget = document.createElement("div");
            widget.className = "g-recaptcha";
            widget.setAttribute("data-sitekey", "k");
            widget.style.width = "300px";
            widget.style.height = "78px";
            widget.textContent = "challenge";
            root.appendChild(widget);
        }"""
    )
    assert await _Driver(page).challenge_present() is True


async def test_widget_beyond_the_first_five_still_blocks(page):
    """There is no index cap: a visible widget after several inert stubs must
    still be found. A capped scan silently missed exactly this shape."""
    stubs = '<div class="g-recaptcha" style="display:none"></div>' * 6
    html = (
        stubs + '<div class="g-recaptcha" data-sitekey="k" style="width:300px;height:78px">x</div>'
    )
    assert await _probe(page, html) is True


async def test_challenge_frame_blocks(page):
    html = '<iframe src="https://www.google.com/recaptcha/api2/bframe?k=x"></iframe>'
    assert await _probe(page, html) is True


async def test_sized_anchor_frame_blocks(page):
    html = '<iframe src="https://www.google.com/recaptcha/api2/anchor?k=x&size=normal"></iframe>'
    assert await _probe(page, html) is True


async def test_enterprise_badge_anchor_frame_does_not_block(page):
    html = '<iframe src="https://www.recaptcha.net/recaptcha/enterprise/anchor?ar=1&k=x"></iframe>'
    assert await _probe(page, html) is False


# --- Cloudflare Turnstile (#251) -----------------------------------------
#
# Synthetic replicas of what real Turnstile rendered against Cloudflare's test
# sitekeys in Chromium (2026-11-30). In every mode the frame URL was the same
# shape (it always contains `/cdn-cgi/challenge-platform/`) and sat in a CLOSED
# shadow root on the container. Only the geometry differed:
#   * invisible mode, or interaction-only with no interaction needed:
#     container 0px tall, frame parked as a 1x1 pixel;
#   * interaction needed (forced-challenge key), or the default appearance:
#     container 65px tall, frame 300x65.

_TS_FRAME = (
    "https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/f/av0/rch/"
    "abc/0x4AAAAAAA/auto/fbE/new/normal?lang=auto"
)


def _turnstile_js(width: int, height: int, *, parked: bool) -> str:
    """Render the way Turnstile does: frame inside a closed shadow root."""
    position = "position:absolute;left:0;top:0;" if parked else ""
    return f"""(el) => {{
        const inner = document.createElement("div");
        el.appendChild(inner);
        const root = inner.attachShadow({{mode: "closed"}});
        const frame = document.createElement("iframe");
        frame.src = "{_TS_FRAME}";
        frame.setAttribute("style", "border:0;{position}width:{width}px;height:{height}px");
        root.appendChild(frame);
        const token = document.createElement("input");
        token.type = "hidden";
        token.name = "cf-turnstile-response";
        el.appendChild(token);
    }}"""


async def _render_turnstile(page, *, width: int, height: int, parked: bool = False):
    await page.set_content('<form><div class="cf-turnstile" data-sitekey="k"></div></form>')
    await page.locator(".cf-turnstile").evaluate(_turnstile_js(width, height, parked=parked))
    await page.wait_for_load_state("load")


async def test_passive_turnstile_does_not_block(page):
    """Invisible mode: the shape that escalated every Turnstile posting."""
    await _render_turnstile(page, width=1, height=1, parked=True)
    assert await _Driver(page).challenge_present() is False


async def test_interactive_turnstile_blocks(page):
    await _render_turnstile(page, width=300, height=65)
    assert await _Driver(page).challenge_present() is True


async def test_interactive_turnstile_frame_blocks_without_a_visible_container(page):
    """The frame rule alone must catch it -- e.g. a container in a closed root."""
    await page.set_content("<div id=host></div>")
    await page.evaluate(
        f"""() => {{
            const root = document.getElementById("host").attachShadow({{mode: "closed"}});
            const frame = document.createElement("iframe");
            frame.src = "{_TS_FRAME}";
            frame.style.width = "300px";
            frame.style.height = "65px";
            root.appendChild(frame);
        }}"""
    )
    await page.wait_for_load_state("load")
    assert await _Driver(page).challenge_present() is True


async def test_hidden_turnstile_frame_does_not_block(page):
    await page.set_content(f'<iframe src="{_TS_FRAME}" style="display:none"></iframe>')
    assert await _Driver(page).challenge_present() is False


async def test_probe_waits_for_turnstile_to_render_before_judging(page):
    """`goto` returns before Turnstile draws; an unrendered container is 0px
    tall in every mode. Judging it then would miss a widget about to ask."""
    await page.set_content('<div class="cf-turnstile" data-sitekey="k"></div>')
    await page.evaluate(
        f"() => setTimeout(() => ({_turnstile_js(300, 65, parked=False)})"
        "(document.querySelector('.cf-turnstile')), 400)"
    )
    assert await _Driver(page).challenge_present() is True


async def test_turnstile_that_never_renders_fails_closed(page):
    await page.set_content('<div class="cf-turnstile" data-sitekey="k"></div>')
    driver = _Driver(page)
    driver._challenge_settle_ms = 300
    with pytest.raises(ChallengeProbeError):
        await driver.challenge_present()


async def test_turnstile_does_not_weaken_recaptcha(page):
    """A passive Turnstile next to a visible reCAPTCHA still blocks."""
    await _render_turnstile(page, width=1, height=1, parked=True)
    await page.evaluate(
        """() => {
            const w = document.createElement("div");
            w.className = "g-recaptcha";
            w.style.width = "300px";
            w.style.height = "78px";
            w.textContent = "x";
            document.body.appendChild(w);
        }"""
    )
    assert await _Driver(page).challenge_present() is True


# --- boundaries ----------------------------------------------------------


async def test_main_frame_url_is_not_matched(page):
    """Host rules describe embedded frames. A form whose own URL merely mentions
    a captcha path must not escalate."""
    await page.goto("data:text/html,<p>/recaptcha/api2/bframe</p>")
    assert await _Driver(page).challenge_present() is False


async def test_a_dead_page_raises_rather_than_reporting_no_challenge(page):
    driver = _Driver(page)
    await page.context.close()
    with pytest.raises(ChallengeProbeError):
        await driver.challenge_present()
