"""The pre-action target check (#250).

A selector that is valid, unique and WRONG is indistinguishable from a correct
one: Playwright's strict mode only rejects ambiguous selectors. #248 shipped
exactly that -- two identical submit buttons collapsed onto one positional
selector that resolved to the wrong one, and nothing downstream noticed. The
loop now proves each selector still points at the field it observed before it
types, uploads, clicks or submits, and escalates whenever it cannot.
"""

from hiresense.runner import AgentLoop, serialize_dom

_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<label for="email">Email</label><input id="email" type="email" />'
    '<label for="phone">Phone</label><input id="phone" type="tel" />'
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)


class _Driver:
    """Resolves selectors against its own HTML unless told otherwise.

    `live` overrides what a selector resolves to in "the browser" -- the
    stand-in for a page that changed, or a selector that was derived wrong.
    """

    def __init__(self, html=_PAGE, live=None, boom=False):
        self.page_html = html
        self.live = dict(live or {})
        self.boom = boom
        self.calls = []

    async def goto(self, url):
        self.calls.append(("goto", url))

    async def html(self):
        return self.page_html

    async def url(self):
        return "https://x.test/apply"

    async def title(self):
        return "Apply"

    async def fill(self, selector, value):
        self.calls.append(("fill", selector, value))

    async def click(self, selector):
        self.calls.append(("click", selector))

    async def upload(self, selector, path):
        self.calls.append(("upload", selector, path))

    async def text(self):
        return "Thanks"

    async def challenge_present(self):
        return False

    async def describe_target(self, selector):
        self.calls.append(("describe", selector))
        if self.boom:
            raise RuntimeError("cdp gone")
        if selector in self.live:
            return self.live[selector]
        fields = serialize_dom(self.page_html, url="https://x.test/apply")["fields"]
        matches = [f for f in fields if f["selector"] == selector]
        if len(matches) != 1:
            return {"count": len(matches), "label": None, "field_type": None}
        return {"count": 1, "label": matches[0]["label"], "field_type": matches[0]["field_type"]}

    async def control_detached(self, selector):
        return True

    async def close(self):
        pass


class _Client:
    def __init__(self, actions):
        self.actions = list(actions)
        self.completed = None

    async def observe(self, attempt_id, observation):
        return self.actions.pop(0) if self.actions else {"kind": "escalate", "reason": "drained"}

    async def heartbeat(self, attempt_id):
        pass

    async def submit_intent(self, attempt_id, selector):
        pass

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return f"/tmp/{kind}.pdf"


def _attempt():
    return {"id": "a1", "application_id": "app-1", "target_url": "https://x.test/apply"}


def _fill(*pairs):
    return {"kind": "fill_fields", "fills": [{"selector": s, "value": v} for s, v in pairs]}


async def _run(driver, actions):
    client = _Client(actions)
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    return client


def _typed(driver):
    return [c for c in driver.calls if c[0] in ("fill", "click", "upload")]


# --- proceeds when the target is proven ----------------------------------


async def test_matching_targets_are_filled_and_submitted():
    driver = _Driver()
    client = await _run(
        driver,
        [_fill(("#email", "a@b.c"), ("#phone", "555")), {"kind": "submit", "selector": "#go"}],
    )
    assert ("fill", "#email", "a@b.c") in driver.calls
    assert ("fill", "#phone", "555") in driver.calls
    assert client.completed[0] == "submitted"


async def test_whitespace_and_case_differences_are_not_a_mismatch():
    """BeautifulSoup joins text nodes with spaces; the DOM does not."""
    driver = _Driver(live={"#email": {"count": 1, "label": "  EMAIL\n", "field_type": "EMAIL"}})
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert ("fill", "#email", "a@b.c") in driver.calls
    assert client.completed is None  # drained -> server-side escalate, not a runner refusal


# --- escalates instead of acting -----------------------------------------


async def test_label_mismatch_escalates_before_typing():
    driver = _Driver(live={"#email": {"count": 1, "label": "Phone", "field_type": "email"}})
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert _typed(driver) == []
    status, evidence = client.completed
    assert status == "escalated"
    assert evidence["fields"] == ["#email"]
    assert "no longer points at the observed field" in evidence["reason"]


async def test_type_mismatch_escalates_before_typing():
    driver = _Driver(live={"#email": {"count": 1, "label": "Email", "field_type": "password"}})
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert _typed(driver) == []
    assert client.completed[0] == "escalated"


async def test_selector_resolving_to_nothing_escalates():
    driver = _Driver(live={"#email": {"count": 0, "label": None, "field_type": None}})
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert _typed(driver) == []
    assert "resolves to 0 elements" in client.completed[1]["reason"]


async def test_ambiguous_live_selector_escalates():
    driver = _Driver(live={"#email": {"count": 2, "label": None, "field_type": None}})
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert _typed(driver) == []
    assert client.completed[0] == "escalated"


async def test_selector_the_runner_never_observed_escalates():
    """The server can only echo observed selectors back; anything else is wrong."""
    driver = _Driver()
    client = await _run(driver, [_fill(("#ssn", "123"))])
    assert _typed(driver) == []
    assert ("describe", "#ssn") not in driver.calls
    assert "matched 0 observed fields" in client.completed[1]["reason"]


async def test_selector_shared_by_two_observed_fields_escalates():
    """Duplicate ids give two fields one selector -- the #248 defect class."""
    html = (
        "<html><body><form>"
        '<label for="x">Email</label><input id="x" />'
        '<label for="x">Phone</label><input id="x" />'
        "</form></body></html>"
    )
    driver = _Driver(html=html, live={"#x": {"count": 1, "label": "Email", "field_type": "text"}})
    client = await _run(driver, [_fill(("#x", "a@b.c"))])
    assert _typed(driver) == []
    assert "matched 2 observed fields" in client.completed[1]["reason"]


async def test_probe_failure_escalates_rather_than_typing():
    driver = _Driver(boom=True)
    client = await _run(driver, [_fill(("#email", "a@b.c"))])
    assert _typed(driver) == []
    assert "could not be resolved" in client.completed[1]["reason"]


async def test_each_fill_is_verified_just_before_it_is_typed():
    """A mismatch mid-batch stops at that field; earlier fields were proven."""
    driver = _Driver(live={"#phone": {"count": 1, "label": "Email", "field_type": "tel"}})
    client = await _run(driver, [_fill(("#email", "a@b.c"), ("#phone", "555"))])
    assert _typed(driver) == [("fill", "#email", "a@b.c")]
    assert client.completed[1]["fields"] == ["#phone"]


async def test_live_submit_on_the_wrong_button_never_clicks():
    """The submit is the irreversible action."""
    driver = _Driver(live={"#go": {"count": 1, "label": "Withdraw", "field_type": "submit"}})
    client = await _run(driver, [{"kind": "submit", "selector": "#go", "dry_run": False}])
    assert ("click", "#go") not in driver.calls
    assert client.completed[0] == "escalated"


async def test_dry_run_surfaces_a_wrong_submit_target_too():
    """The dry-run tape must show what the live run would have refused."""
    driver = _Driver(live={"#go": {"count": 1, "label": "Withdraw", "field_type": "submit"}})
    client = await _run(driver, [{"kind": "submit", "selector": "#go", "dry_run": True}])
    assert client.completed[0] == "escalated"


async def test_upload_on_the_wrong_input_never_attaches():
    html = (
        "<html><body><form>"
        '<label for="cv">Resume</label><input id="cv" type="file" />'
        "</form></body></html>"
    )
    driver = _Driver(html=html, live={"#cv": {"count": 1, "label": "Photo", "field_type": "file"}})
    client = await _run(driver, [{"kind": "upload_file", "selector": "#cv", "artifact": "cv"}])
    assert _typed(driver) == []
    assert client.completed[0] == "escalated"
