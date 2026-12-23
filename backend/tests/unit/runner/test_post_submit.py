"""After a live submit click, doubt escalates instead of reporting success (#254).

Every click used to be reported as "submitted", which hid a form that stayed put
(validation errors, an invisible captcha rejecting the token) and a challenge
that only appears once submit is pressed. Both now go to a human.
"""

from hiresense.runner import AgentLoop, serialize_dom

_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<label for="email">Email</label><input id="email" type="email">'
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)
_THANKS = "<html><body><h1>Thank you for applying</h1></body></html>"
# The spinner swap (#265 review): the button is gone, but the form is still up.
_SPINNER = (
    "<html><body><form>"
    '<label for="email">Email</label><input id="email" type="email">'
    '<div class="spinner">Submitting...</div>'
    "</form></body></html>"
)
_APPLY_URL = "https://x.test/apply"
_THANKS_URL = "https://x.test/thanks"


class _Driver:
    """A page with a before-click and an after-click state.

    `after_html` / `after_url` are what the page looks like once submit is
    clicked; `describe_target` counts against whichever state is current, the
    way the real browser would.
    """

    def __init__(
        self,
        *,
        after_html=_THANKS,
        after_url=_THANKS_URL,
        detached=True,
        challenge_after_click=False,
        boom=False,
    ):
        self.after_html = after_html
        self.after_url = after_url
        self.detached = detached
        self.challenge_after_click = challenge_after_click
        self.boom = boom
        self.clicked = False
        self.calls = []

    async def goto(self, url):
        pass

    async def html(self):
        return self.after_html if self.clicked else _PAGE

    async def url(self):
        return self.after_url if self.clicked else _APPLY_URL

    async def title(self):
        return "Apply"

    async def fill(self, selector, value):
        pass

    async def click(self, selector):
        self.clicked = True
        self.calls.append(("click", selector))

    async def upload(self, selector, path):
        pass

    async def text(self):
        return "Thank you" if self.after_html is _THANKS else "Please fix the errors below"

    async def challenge_present(self):
        return self.clicked and self.challenge_after_click

    async def describe_target(self, selector):
        fields = serialize_dom(await self.html(), url=await self.url())["fields"]
        matches = [f for f in fields if f["selector"] == selector]
        if len(matches) != 1:
            return {"count": len(matches), "label": None, "field_type": None}
        return {"count": 1, "label": matches[0]["label"], "field_type": matches[0]["field_type"]}

    async def control_detached(self, selector):
        self.calls.append(("detached?", selector))
        if self.boom:
            raise RuntimeError("cdp gone")
        return self.detached

    async def close(self):
        pass


class _Client:
    def __init__(self, actions, *, log=None, intent_error=None):
        self.actions = list(actions)
        self.completed = None
        self.intents = []
        # Shared with the driver's `calls`, so tests can assert the checkpoint
        # is recorded BEFORE the click.
        self.log = log if log is not None else []
        self.intent_error = intent_error

    async def observe(self, attempt_id, observation):
        return self.actions.pop(0)

    async def heartbeat(self, attempt_id):
        pass

    async def submit_intent(self, attempt_id, selector):
        if self.intent_error is not None:
            raise self.intent_error
        self.intents.append(selector)
        self.log.append(("submit_intent", selector))

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return None


def _attempt():
    return {"id": "a1", "application_id": "app-1", "target_url": "https://x.test/apply"}


async def _submit(driver, *, dry_run=False, intent_error=None):
    client = _Client(
        [{"kind": "submit", "selector": "#go", "dry_run": dry_run}],
        log=driver.calls,
        intent_error=intent_error,
    )
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    return client


async def test_navigation_to_a_confirmation_page_is_reported_submitted():
    driver = _Driver()
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "submitted"
    assert evidence["final_url"] == _THANKS_URL
    assert "submit_clicked" not in evidence


async def test_spa_thank_you_on_the_same_url_is_reported_submitted():
    """Form replaced in place: no URL change, but every observed field is gone."""
    driver = _Driver(after_url=_APPLY_URL)
    client = await _submit(driver)
    assert client.completed[0] == "submitted"


async def test_spinner_swap_then_rerendered_form_escalates():
    """The button detached (spinner) and the form came back with errors."""
    driver = _Driver(after_html=_PAGE, after_url=_APPLY_URL)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "escalated"
    assert evidence["submit_clicked"] is True


async def test_submit_gone_but_form_fields_still_up_escalates():
    """No URL change and the form's other fields are still there: not landed."""
    driver = _Driver(after_html=_SPINNER, after_url=_APPLY_URL)
    client = await _submit(driver)
    assert client.completed[0] == "escalated"
    assert "did not leave the page" in client.completed[1]["reason"]


async def test_fragment_only_url_change_is_not_a_navigation():
    driver = _Driver(after_html=_SPINNER, after_url=_APPLY_URL + "#errors")
    client = await _submit(driver)
    assert client.completed[0] == "escalated"


async def test_server_rendered_error_page_at_a_new_url_escalates():
    """A POST that re-renders the form at a new URL brings the submit control back."""
    driver = _Driver(after_html=_PAGE, after_url="https://x.test/apply/submit")
    client = await _submit(driver)
    assert client.completed[0] == "escalated"


async def test_form_that_stays_put_escalates_instead_of_reporting_success():
    driver = _Driver(after_html=_PAGE, after_url=_APPLY_URL, detached=False)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "escalated"
    assert "did not leave the page" in evidence["reason"]
    assert "before resuming" in evidence["reason"]
    assert evidence["fields"] == ["#go"]
    assert evidence["submit_clicked"] is True
    # The evidence a reviewer needs is still captured.
    assert evidence["confirmation_text"] == "Please fix the errors below"
    assert driver.calls.count(("click", "#go")) == 1


async def test_challenge_after_the_click_escalates():
    driver = _Driver(challenge_after_click=True)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "escalated"
    assert "challenge" in evidence["reason"]
    assert evidence["submit_clicked"] is True


async def test_unconfirmable_submit_escalates():
    driver = _Driver(boom=True)
    client = await _submit(driver)
    assert client.completed[0] == "escalated"


async def test_dry_run_neither_clicks_nor_waits_for_confirmation():
    driver = _Driver(detached=False)
    client = await _submit(driver, dry_run=True)
    assert driver.calls == []
    assert client.completed[0] == "submitted"
    assert client.completed[1]["dry_run"] is True


async def test_live_submit_records_the_checkpoint_before_clicking():
    """#269: the server must know about the click before it happens, so a crash
    between the click and /complete cannot re-queue the attempt."""
    driver = _Driver()
    client = await _submit(driver)
    assert client.intents == ["#go"]
    assert driver.calls[:2] == [("submit_intent", "#go"), ("click", "#go")]


async def test_dry_run_never_records_the_checkpoint():
    driver = _Driver()
    client = await _submit(driver, dry_run=True)
    assert client.intents == []
    assert ("submit_intent", "#go") not in driver.calls


async def test_unconfirmed_checkpoint_means_no_click_and_no_report():
    """No checkpoint, no click. The run also does not complete the attempt: a
    refusal means it is no longer this runner's, and otherwise the lease sweep
    decides from what the server recorded."""
    driver = _Driver()
    client = await _submit(driver, intent_error=RuntimeError("not leased"))
    assert ("click", "#go") not in driver.calls
    assert client.completed is None
