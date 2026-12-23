"""The driver-side captcha probe.

`page.content()` serializes neither shadow roots nor cross-origin frame
contents, so a challenge rendered into either is invisible to the DOM
serializer. The driver can see both, so the loop asks it and ORs the answer in.
"""

from hiresense.runner import AgentLoop, serialize_dom

_PAGE = (
    "<html><head><title>Apply</title></head><body>"
    '<form><button id="go" type="submit">Apply</button></form></body></html>'
)


class _Driver:
    """Driver whose challenge probe is configurable."""

    def __init__(self, challenge=False, boom=False):
        self._challenge = challenge
        self._boom = boom
        self.calls = []
        self.probes = 0

    async def goto(self, url):
        self.calls.append(("goto", url))

    async def html(self):
        return _PAGE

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
        return "done"

    async def challenge_present(self):
        self.probes += 1
        if self._boom:
            raise RuntimeError("cdp gone")
        return self._challenge

    async def describe_target(self, selector):
        """Resolve against this fake's own HTML, the way the browser would."""
        page = await self.html()
        fields = serialize_dom(page, url="https://x.test/apply")["fields"]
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
        self.observations = []
        self.completed = None

    async def observe(self, attempt_id, observation):
        self.observations.append(observation)
        return self.actions.pop(0) if self.actions else {"kind": "escalate", "reason": "drained"}

    async def heartbeat(self, attempt_id):
        pass

    async def submit_intent(self, attempt_id, selector):
        pass

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return None


def _attempt():
    return {"id": "a1", "application_id": "app-1", "target_url": "https://x.test/apply"}


async def test_driver_reported_challenge_reaches_the_server():
    """The HTML has no captcha marker at all; only the driver knows."""
    driver = _Driver(challenge=True)
    client = _Client([{"kind": "escalate", "reason": "captcha", "fields": []}])
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    assert client.observations[0]["captcha_detected"] is True


async def test_clean_page_stays_clean():
    driver = _Driver(challenge=False)
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    assert client.observations[0]["captcha_detected"] is False


async def test_probe_failure_fails_closed():
    """A probe that cannot answer must escalate, not proceed.

    "I could not tell whether a human is being challenged" is not the same
    answer as "there is no challenge". Reporting the latter would let the agent
    type the candidate's data into a page nobody verified.
    """
    driver = _Driver(boom=True)
    client = _Client([{"kind": "escalate", "reason": "unverified", "fields": []}])
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    assert client.observations[0]["captcha_detected"] is True
    assert client.completed is None


async def test_probe_is_skipped_when_the_html_already_shows_a_challenge():
    """No point paying for a round-trip the serializer already answered."""

    class _CaptchaHtmlDriver(_Driver):
        async def html(self):
            return (
                '<html><body><iframe src="https://google.com/recaptcha/api2/bframe?k=x">'
                "</iframe></body></html>"
            )

    driver = _CaptchaHtmlDriver(challenge=False)
    client = _Client([{"kind": "escalate", "reason": "captcha", "fields": []}])
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    assert client.observations[0]["captcha_detected"] is True
    assert driver.probes == 0
