"""After a live submit click, doubt escalates instead of reporting success (#254).

Every click used to be reported as "submitted", which hid a form that stayed put
(validation errors, an invisible captcha rejecting the token) and a challenge
that only appears once submit is pressed. Both now go to a human.
"""

from hiresense.runner import AgentLoop, serialize_dom

_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)


class _Driver:
    def __init__(self, *, landed=True, challenge_after_click=False, boom=False):
        self.landed = landed
        self.challenge_after_click = challenge_after_click
        self.boom = boom
        self.clicked = False
        self.calls = []

    async def goto(self, url):
        pass

    async def html(self):
        return _PAGE

    async def url(self):
        return "https://x.test/thanks" if self.clicked else "https://x.test/apply"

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
        return "Please fix the errors below" if not self.landed else "Thank you"

    async def challenge_present(self):
        return self.clicked and self.challenge_after_click

    async def describe_target(self, selector):
        field = serialize_dom(_PAGE, url="https://x.test")["fields"][0]
        return {"count": 1, "label": field["label"], "field_type": field["field_type"]}

    async def control_detached(self, selector):
        self.calls.append(("detached?", selector))
        if self.boom:
            raise RuntimeError("cdp gone")
        return self.landed

    async def close(self):
        pass


class _Client:
    def __init__(self, actions):
        self.actions = list(actions)
        self.completed = None

    async def observe(self, attempt_id, observation):
        return self.actions.pop(0)

    async def heartbeat(self, attempt_id):
        pass

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return None


def _attempt():
    return {"id": "a1", "application_id": "app-1", "target_url": "https://x.test/apply"}


async def _submit(driver, *, dry_run=False):
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": dry_run}])
    await AgentLoop(client, driver, max_steps=3).run(_attempt())
    return client


async def test_submit_that_leaves_the_page_is_reported_submitted():
    driver = _Driver(landed=True)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "submitted"
    assert evidence["final_url"] == "https://x.test/thanks"


async def test_form_that_stays_put_escalates_instead_of_reporting_success():
    driver = _Driver(landed=False)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "escalated"
    assert "did not leave the page" in evidence["reason"]
    assert "before resuming" in evidence["reason"]
    assert evidence["fields"] == ["#go"]
    # The evidence a reviewer needs is still captured.
    assert evidence["confirmation_text"] == "Please fix the errors below"
    assert driver.calls.count(("click", "#go")) == 1


async def test_challenge_after_the_click_escalates():
    driver = _Driver(landed=True, challenge_after_click=True)
    client = await _submit(driver)
    status, evidence = client.completed
    assert status == "escalated"
    assert "challenge" in evidence["reason"]


async def test_unconfirmable_submit_escalates():
    driver = _Driver(boom=True)
    client = await _submit(driver)
    assert client.completed[0] == "escalated"


async def test_dry_run_neither_clicks_nor_waits_for_confirmation():
    driver = _Driver(landed=False)
    client = await _submit(driver, dry_run=True)
    assert driver.calls == []
    assert client.completed[0] == "submitted"
    assert client.completed[1]["dry_run"] is True
