"""The real PlaywrightDriver target check, against a headless browser (#250).

Opt-in, like `test_playwright_probe.py`:

    uv sync --extra agent && uv run playwright install chromium
    uv run python -m pytest -m playwright

The fake-driver loop tests prove the loop refuses on a mismatch. These prove the
other half: that the in-browser fingerprint script reads back what the
BeautifulSoup serializer recorded, on every label shape the serializer handles.
If the two drift, every fill escalates -- safe, but useless -- so each shape the
serializer resolves gets a case here.
"""

import pytest

from hiresense.runner import fingerprint_matches, serialize_dom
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
        yield await context.new_page()
        await browser.close()


_SHAPES = (
    # label[for]
    '<label for="email">Email <span class="req">*</span></label><input id="email" type="email">',
    # enclosing label, text split across inline elements
    "<label><b>First</b> name<input name=first_name></label>",
    # icon svg inside the label is stripped by both sides
    '<label for="ph"><svg><title>phone icon</title></svg>Phone</label><input id="ph" type="tel">',
    # attribute fallbacks, in serializer order
    '<input aria-label="City" name="city_field">',
    '<input placeholder="Postcode" name="zip">',
    '<input title="Country" name="country">',
    '<input name="only_a_name">',
    # non-input controls
    '<label for="why">Why us?</label><textarea id="why"></textarea>',
    '<label for="src">Source</label><select id="src"><option>LinkedIn</option></select>',
    # Greenhouse's submit: no id, no name, positional selector
    '<div><button type="submit">Submit application</button></div>',
    # submit input with nothing to read a label from
    '<input type="submit" value="Apply" id="sub">',
    # unknown type normalises to text on both sides
    '<input id="site" type="x-custom" aria-label="Website">',
)


@pytest.mark.parametrize("shape", _SHAPES)
async def test_live_fingerprint_matches_the_serialized_one(page, shape):
    await page.set_content(f"<html><body><form id='f'>{shape}</form></body></html>")
    fields = serialize_dom(await page.content(), url="https://x.test")["fields"]
    assert fields, "the serializer should have found the control"
    driver = _Driver(page)
    for field in fields:
        live = await driver.describe_target(field["selector"])
        assert live["count"] == 1, field
        assert fingerprint_matches(
            expected_label=field["label"],
            expected_type=field["field_type"],
            live_label=live["label"],
            live_type=live["field_type"],
        ), (field, live)


async def test_identical_sibling_buttons_get_distinct_verified_selectors(page):
    """The exact #248 shape: mobile + desktop copies of one submit button."""
    await page.set_content(
        "<html><body><form id='f'><div>"
        '<button type="submit">Submit</button><button type="submit">Submit</button>'
        "</div></form></body></html>"
    )
    fields = serialize_dom(await page.content(), url="https://x.test")["fields"]
    selectors = [f["selector"] for f in fields]
    assert len(set(selectors)) == 2
    for selector in selectors:
        assert (await _Driver(page).describe_target(selector))["count"] == 1


async def test_misdirected_selector_is_caught(page):
    """A valid, unique selector pointing at the wrong control must not match."""
    await page.set_content(
        "<html><body><form id='f'><div>"
        '<button type="submit">Withdraw application</button>'
        '<button type="submit">Submit application</button>'
        "</div></form></body></html>"
    )
    fields = serialize_dom(await page.content(), url="https://x.test")["fields"]
    submit = next(f for f in fields if f["label"] == "Submit application")
    wrong = submit["selector"].replace("nth-of-type(2)", "nth-of-type(1)")
    live = await _Driver(page).describe_target(wrong)
    assert live["count"] == 1
    assert not fingerprint_matches(
        expected_label=submit["label"],
        expected_type=submit["field_type"],
        live_label=live["label"],
        live_type=live["field_type"],
    )


async def test_ambiguous_selector_reports_its_count(page):
    await page.set_content("<html><body><input class='x'><input class='x'></body></html>")
    live = await _Driver(page).describe_target("input.x")
    assert live == {"count": 2, "label": None, "field_type": None}


# --- post-submit confirmation (#254) ---------------------------------------


async def test_submit_control_replaced_by_a_thank_you_counts_as_landed(page):
    await page.set_content(
        "<html><body><form id='f'><button id='go' type='button' "
        "onclick=\"setTimeout(() => document.getElementById('f').outerHTML = "
        "'<p>Thanks!</p>', 200)\">Submit</button></form></body></html>"
    )
    await page.click("#go")
    assert await _Driver(page).control_detached("#go") is True


async def test_submit_control_that_stays_put_is_not_landed(page):
    """Validation errors, or an invisible captcha rejecting the token."""
    await page.set_content(
        "<html><body><form id='f'><button id='go' type='button' "
        "onclick=\"document.body.insertAdjacentHTML('beforeend', '<p>Fix errors</p>')\">"
        "Submit</button></form></body></html>"
    )
    await page.click("#go")
    assert await _Driver(page).control_detached("#go") is False


async def test_hidden_but_present_submit_control_is_not_landed(page):
    """A challenge overlay that hides the form has not submitted anything."""
    await page.set_content(
        "<html><body><form id='f'><button id='go' type='button' "
        "onclick=\"this.style.display = 'none'\">Submit</button></form></body></html>"
    )
    await page.click("#go")
    assert await _Driver(page).control_detached("#go") is False
