"""Filling a whole form, with the real loop, driver and form agent.

Opt-in, like `test_playwright_probe.py`. Typed text and attached files are not
part of a page's HTML, so only a real browser shows whether the agent notices
what it has already entered.
"""

import pytest

from hiresense.runner import AgentLoop, serialize_dom
from hiresense.runner.playwright_driver import PlaywrightDriver
from hiresense.submission.domain import AgentContext, FormAgentService, PageObservation

pytestmark = pytest.mark.playwright

_ORIGIN = "https://x.test"
# Greenhouse's shape: a decoy "Apply" button first, and a CV input labelled "Attach".
_FORM = """
<html><body><button type="button" id="top">Apply</button><form>
  <label for="email">Email</label><input id="email" type="email" required>
  <div role="group" aria-labelledby="cv-title" aria-required="true">
    <div id="cv-title">Currículum<span>*</span></div>
    <button type="button">Attach</button>
    <label for="resume">Attach</label><input id="resume" type="file">
  </div>
  <button id="go" type="submit">Submit application</button>
</form></body></html>
"""
_CLEARS_EMAIL = _FORM.replace(
    "</form>",
    "</form><script>document.getElementById('email').addEventListener("
    "'input', (e) => { e.target.value = ''; });</script>",
)


class _Driver(PlaywrightDriver):
    """PlaywrightDriver with a Page injected, bypassing CDP connect."""

    def __init__(self, page):
        self._page = page
        self._challenge_settle_ms = 1000
        self._submit_confirm_ms = 1000
        self._options_ms = 1000


class _Client:
    """The server side in-process: the real form agent, in dry-run."""

    def __init__(self, cv_path):
        self._agent = FormAgentService(None, confidence_threshold=0.75, dry_run=True)
        self._cv_path = cv_path
        self.kinds = []
        self.completed = None

    async def observe(self, attempt_id, observation):
        action = await self._agent.next_action(
            observation=PageObservation(**observation),
            context=AgentContext(prefill={"email": "ada@example.com"}, needs_cv_upload=True),
        )
        self.kinds.append(action.kind)
        return action.model_dump(mode="json")

    async def heartbeat(self, attempt_id):
        pass

    async def artifact(self, application_id, kind):
        return str(self._cv_path)

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)


@pytest.fixture()
async def page():
    playwright = pytest.importorskip("playwright.async_api")
    async with playwright.async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        yield await browser.new_page()
        await browser.close()


async def _run(page, html, tmp_path) -> _Client:
    cv = tmp_path / "cv.pdf"
    cv.write_bytes(b"%PDF-1.4")
    await page.route(
        f"{_ORIGIN}/**",
        lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html),
    )
    client = _Client(cv)
    loop = AgentLoop(client, _Driver(page), max_steps=10, submit_settle_ms=0)
    await loop.run({"id": "a1", "application_id": "app-1", "target_url": f"{_ORIGIN}/apply"})
    return client


async def test_fills_each_thing_once_then_stops_at_the_real_submit(page, tmp_path):
    client = await _run(page, _FORM, tmp_path)

    assert client.kinds == ["upload_file", "fill_fields", "submit"]
    status, evidence = client.completed
    assert status == "submitted"
    assert evidence["dry_run"] is True
    assert evidence["submit_selector"] == "#go"
    assert await page.input_value("#email") == "ada@example.com"
    assert await page.evaluate("document.getElementById('resume').files[0].name") == "cv.pdf"


async def test_a_field_that_will_not_keep_its_value_escalates(page, tmp_path):
    client = await _run(page, _CLEARS_EMAIL, tmp_path)

    assert client.kinds == ["upload_file", "fill_fields", "fill_fields"]
    assert client.completed[0] == "escalated"


@pytest.mark.parametrize(
    "options",
    [
        "<option>Yes</option><option>No</option>",
        "<option value=''>Select...</option><option>Yes</option><option>No</option>",
        "<option value='' selected>Select...</option><option>Yes</option><option>No</option>",
        "<option disabled>Select...</option><option>Yes</option><option>No</option>",
    ],
)
async def test_an_untouched_dropdown_is_not_an_answer(page, options):
    """A browser shows some option before anyone chooses one."""
    await page.set_content(f"<select id='visa' required>{options}</select>")

    async def current_value():
        (field,) = serialize_dom(await _Driver(page).html(), url=_ORIGIN)["fields"]
        return field["current_value"]

    assert await current_value() is None
    await page.select_option("#visa", label="No")
    assert await current_value() == "No"


async def test_an_option_the_page_preselected_counts_as_filled(page):
    await page.set_content("<select id='c'><option>Peru</option><option selected>Chile</option>")
    (field,) = serialize_dom(await _Driver(page).html(), url=_ORIGIN)["fields"]
    assert field["current_value"] == "Chile"


async def test_a_ticked_checkbox_and_a_dropdown_read_the_same_in_page_and_target(page):
    await page.set_content(
        "<input id='ok' type='checkbox' value='yes'><input id='v' role='combobox'>"
    )
    await page.check("#ok")
    driver = _Driver(page)
    box, dropdown = serialize_dom(await driver.html(), url=_ORIGIN)["fields"]
    assert box["current_value"] == "yes"
    assert dropdown["field_type"] == "combobox"
    assert (await driver.describe_target("#v"))["field_type"] == "combobox"


# react-select's shape: the list exists only while open, and the choice is shown
# in a sibling of the input, whose own value stays empty.
_REACT_SELECT = """
<label for="v">Visa?</label>
<div class="select__control"><div id="shown"></div>
  <input id="v" role="combobox" aria-required="true" style="opacity:0"></div>
<div id="menu"></div>
<script>
  const input = document.getElementById("v");
  const menu = document.getElementById("menu");
  const close = () => { menu.innerHTML = ""; input.removeAttribute("aria-controls"); };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") close();
    if (e.key !== "ArrowDown") return;
    input.setAttribute("aria-controls", "list");
    menu.innerHTML = '<div id="list" role="listbox"><div role="option">Yes, now</div>'
      + '<div role="option">Yes</div><div role="option">No</div></div>';
    menu.querySelectorAll("[role=option]").forEach((o) => o.addEventListener("click", () => {
      document.getElementById("shown").innerHTML =
        '<div class="select__single-value">' + o.textContent + "</div>";
      close();
    }));
  });
</script>
"""


async def test_a_searchable_dropdown_is_read_and_chosen_exactly(page):
    await page.set_content(_REACT_SELECT)
    driver = _Driver(page)

    async def chosen():
        (field,) = serialize_dom(await driver.html(), url=_ORIGIN)["fields"]
        return field["current_value"]

    assert await driver.options("#v") == ["Yes, now", "Yes", "No"]
    assert await page.locator("[role=listbox]").count() == 0
    assert await chosen() is None

    await driver.choose("#v", "Yes")
    assert await chosen() == "Yes"

    with pytest.raises(ValueError, match="0 options"):
        await driver.choose("#v", "Perhaps")
    assert await chosen() == "Yes"


async def test_a_plain_dropdown_is_chosen_by_its_text(page):
    await page.set_content(
        "<select id='s'><option value=''>Select</option><option value='1'>No</option></select>"
    )
    driver = _Driver(page)
    await driver.choose("#s", "No")
    (field,) = serialize_dom(await driver.html(), url=_ORIGIN)["fields"]
    assert field["current_value"] == "No"
