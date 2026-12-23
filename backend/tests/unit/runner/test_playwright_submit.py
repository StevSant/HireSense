"""The post-submit confirmation, end to end in a real headless browser (#265).

Opt-in, like `test_playwright_probe.py`:

    uv sync --extra agent && uv run playwright install chromium
    uv run python -m pytest -m playwright

`control_detached` returning True is necessary but not sufficient: an SPA that
swaps the submit button for a spinner detaches it, then re-renders the form with
errors. These drive the real `AgentLoop` + `PlaywrightDriver` pair against pages
served from a stubbed origin, so the detach, the settle and the re-check all run
against a live DOM.
"""

import pytest

from hiresense.runner import AgentLoop
from hiresense.runner.playwright_driver import PlaywrightDriver

pytestmark = pytest.mark.playwright

_ORIGIN = "https://x.test"
_SETTLE_MS = 800

_FIELDS = (
    '<label for="email">Email</label><input id="email" name="email" type="email">'
    '<button id="go" type="submit">Submit application</button>'
)

# The review's shape: the button becomes a spinner, then the form comes back
# with a validation error -- well inside the settle window.
_SPINNER_THEN_ERRORS = (
    "<html><body><form id='f' onsubmit='event.preventDefault()'>" + _FIELDS + "</form><script>"
    "const fields = document.getElementById('f').innerHTML;"
    "document.getElementById('go').addEventListener('click', (e) => {"
    "  e.target.outerHTML = '<div class=\"spinner\">Submitting...</div>';"
    "  setTimeout(() => {"
    "    document.getElementById('f').innerHTML ="
    "      '<p class=\"error\">Email is invalid</p>' + fields;"
    "  }, 200);"
    "});"
    "</script></body></html>"
)

# A real navigation: the browser POSTs the form to a confirmation page.
_POSTS_TO_THANKS = (
    f"<html><body><form id='f' method='post' action='{_ORIGIN}/thanks'>"
    + _FIELDS
    + "</form></body></html>"
)

# An SPA that replaces the whole form with a thank-you on the same URL.
_SPA_THANK_YOU = (
    "<html><body><form id='f' onsubmit='event.preventDefault()'>" + _FIELDS + "</form><script>"
    "document.getElementById('go').addEventListener('click', () => {"
    "  setTimeout(() => {"
    "    document.getElementById('f').outerHTML = '<h1>Thanks for applying!</h1>';"
    "  }, 100);"
    "});"
    "</script></body></html>"
)

_THANKS = "<html><body><h1>Application received</h1></body></html>"


class _Driver(PlaywrightDriver):
    """PlaywrightDriver with a Page injected, bypassing CDP connect."""

    def __init__(self, page):
        self._page = page
        self._challenge_settle_ms = 3000
        self._submit_confirm_ms = 2000


class _Client:
    def __init__(self):
        self.completed = None

    async def observe(self, attempt_id, observation):
        return {"kind": "submit", "selector": "#go", "dry_run": False}

    async def heartbeat(self, attempt_id):
        pass

    async def submit_intent(self, attempt_id, selector):
        pass

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return None


@pytest.fixture()
async def page():
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        yield await context.new_page()
        await browser.close()


async def _run(page, form_html: str) -> tuple[str, dict]:
    pages = {"/apply": form_html, "/thanks": _THANKS}

    async def _serve(route):
        path = route.request.url.removeprefix(_ORIGIN).split("?")[0]
        await route.fulfill(status=200, content_type="text/html", body=pages.get(path, ""))

    await page.route(f"{_ORIGIN}/**", _serve)
    client = _Client()
    loop = AgentLoop(client, _Driver(page), max_steps=3, submit_settle_ms=_SETTLE_MS)
    await loop.run({"id": "a1", "application_id": "app-1", "target_url": f"{_ORIGIN}/apply"})
    assert client.completed is not None
    return client.completed


async def test_spinner_swap_then_rerendered_form_escalates(page):
    status, evidence = await _run(page, _SPINNER_THEN_ERRORS)
    assert status == "escalated", evidence
    assert evidence["submit_clicked"] is True
    assert "Email is invalid" in evidence["confirmation_text"]


async def test_real_navigation_to_a_confirmation_page_is_submitted(page):
    status, evidence = await _run(page, _POSTS_TO_THANKS)
    assert status == "submitted", evidence
    assert evidence["final_url"] == f"{_ORIGIN}/thanks"


async def test_spa_thank_you_on_the_same_url_is_submitted(page):
    status, evidence = await _run(page, _SPA_THANK_YOU)
    assert status == "submitted", evidence
    assert evidence["final_url"] == f"{_ORIGIN}/apply"
