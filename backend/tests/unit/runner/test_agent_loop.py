from unittest.mock import AsyncMock

import httpx
import pytest

from hiresense.runner import (
    LEASE_TOKEN_HEADER,
    AgentLoop,
    LeaseLostError,
    SubmissionClient,
    serialize_dom,
)

# Every selector the scripted actions below target, so the pre-action target
# check finds each one exactly once with a matching label and type.
_FORM_PAGE = (
    "<html><head><title>Apply</title></head><body><form>"
    '<label for="a">First name</label><input id="a" />'
    '<label for="b">Last name</label><input id="b" />'
    '<label for="cv">Resume</label><input id="cv" type="file" />'
    '<button id="next" type="button">Next</button>'
    '<button id="go" type="submit">Submit application</button>'
    "</form></body></html>"
)


class _Driver:
    def __init__(self, html=_FORM_PAGE):
        self.page_html = html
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
        return "Application submitted. Thank you."

    async def challenge_present(self):
        return False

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
        self.calls.append(("close",))


class _Client:
    def __init__(self, actions):
        self.actions = list(actions)
        self.completed = None
        self.heartbeats = 0
        self.observations = []

    async def observe(self, attempt_id, observation):
        self.observations.append(observation)
        return self.actions.pop(0) if self.actions else {"kind": "escalate", "reason": "drained"}

    async def heartbeat(self, attempt_id):
        self.heartbeats += 1

    async def submit_intent(self, attempt_id, selector):
        pass

    async def complete(self, attempt_id, status, evidence):
        self.completed = (status, evidence)

    async def artifact(self, application_id, kind):
        return f"/tmp/{kind}.pdf"


def _attempt():
    return {
        "id": "a1",
        "application_id": "app-1",
        "target_url": "https://x.test/apply",
    }


async def test_dry_run_submit_never_clicks():
    driver = _Driver()
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert ("click", "#go") not in driver.calls
    assert client.completed[0] == "submitted"
    assert client.completed[1]["dry_run"] is True
    assert "Application submitted" in client.completed[1]["confirmation_text"]


async def test_live_submit_clicks_exactly_once():
    driver = _Driver()
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": False}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert driver.calls.count(("click", "#go")) == 1
    assert client.completed[1]["dry_run"] is False


async def test_navigates_to_the_target_first():
    driver = _Driver()
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert driver.calls[0] == ("goto", "https://x.test/apply")


async def test_fill_action_types_every_field():
    driver = _Driver()
    client = _Client(
        [
            {
                "kind": "fill_fields",
                "fills": [
                    {"selector": "#a", "value": "one"},
                    {"selector": "#b", "value": "two"},
                ],
            },
            {"kind": "submit", "selector": "#go", "dry_run": True},
        ]
    )
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert ("fill", "#a", "one") in driver.calls
    assert ("fill", "#b", "two") in driver.calls


async def test_upload_action_fetches_the_artifact_then_attaches_it():
    driver = _Driver()
    client = _Client(
        [
            {"kind": "upload_file", "selector": "#cv", "artifact": "cv"},
            {"kind": "submit", "selector": "#go", "dry_run": True},
        ]
    )
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert ("upload", "#cv", "/tmp/cv.pdf") in driver.calls


async def test_step_ceiling_terminates_a_looping_form():
    driver = _Driver()
    client = _Client([{"kind": "click", "selector": "#next"}] * 10)
    await AgentLoop(client, driver, max_steps=3, submit_settle_ms=0).run(_attempt())
    assert driver.calls.count(("click", "#next")) == 3
    assert client.completed[0] == "failed"
    assert "ceiling" in client.completed[1]["reason"]


async def test_escalate_action_ends_the_loop_without_completing():
    driver = _Driver()
    client = _Client([{"kind": "escalate", "reason": "captcha", "fields": []}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    # The server already moved it to escalated; the runner must not overwrite that.
    assert client.completed is None


async def test_heartbeat_is_sent_between_steps():
    driver = _Driver()
    client = _Client(
        [
            {"kind": "click", "selector": "#next"},
            {"kind": "submit", "selector": "#go", "dry_run": True},
        ]
    )
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert client.heartbeats == 1


async def test_observation_sent_to_the_server_is_sanitized():
    driver = _Driver("<html><body><script>alert(1)</script><p>hi</p></body></html>")
    client = _Client([{"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert "alert(" not in client.observations[0]["page_text"]


class _LeaseLostClient(_Client):
    async def heartbeat(self, attempt_id):
        self.heartbeats += 1
        raise LeaseLostError(attempt_id, 409)


async def test_a_lost_lease_stops_the_run_without_reporting():
    """#275: a 409 heartbeat (resumed, abandoned or swept) means stop, not proceed."""
    driver = _Driver()
    client = _LeaseLostClient(
        [
            {"kind": "click", "selector": "#next"},
            {"kind": "submit", "selector": "#go", "dry_run": False},
        ]
    )
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert client.heartbeats == 1
    assert len(client.observations) == 1
    assert ("click", "#go") not in driver.calls
    # The attempt is no longer ours: no outcome is reported over the server's state.
    assert client.completed is None


def _http_client(status_code):
    client = SubmissionClient("http://t", token="")
    client._http = httpx.AsyncClient(
        base_url="http://t",
        transport=httpx.MockTransport(lambda request: httpx.Response(status_code, json={})),
    )
    return client


@pytest.mark.parametrize("status_code", [404, 409])
async def test_client_heartbeat_raises_when_the_lease_is_gone(status_code):
    client = _http_client(status_code)
    with pytest.raises(LeaseLostError):
        await client.heartbeat("a1")
    await client.aclose()


@pytest.mark.parametrize("status_code", [200, 500, 503])
async def test_client_heartbeat_tolerates_a_missed_beat(status_code):
    client = _http_client(status_code)
    await client.heartbeat("a1")
    await client.aclose()


class _ObserveRefusedClient(_Client):
    async def observe(self, attempt_id, observation):
        self.observations.append(observation)
        raise LeaseLostError(attempt_id, 409)


async def test_a_refused_observe_stops_the_run_without_reporting():
    """#275 follow-up: observe on an attempt no runner holds is a stop, like a
    refused heartbeat."""
    driver = _Driver()
    client = _ObserveRefusedClient([])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert len(client.observations) == 1
    assert client.completed is None
    assert client.heartbeats == 0
    assert not any(call[0] in {"click", "fill", "upload"} for call in driver.calls)


@pytest.mark.parametrize("status_code", [404, 409])
async def test_client_observe_raises_when_the_lease_is_gone(status_code):
    client = _http_client(status_code)
    with pytest.raises(LeaseLostError):
        await client.observe("a1", {})
    await client.aclose()


async def test_client_observe_still_raises_on_a_server_error():
    client = _http_client(500)
    with pytest.raises(httpx.HTTPStatusError):
        await client.observe("a1", {})
    await client.aclose()


# --- #277: fencing ------------------------------------------------------------


class _IntentRefusedClient(_Client):
    async def submit_intent(self, attempt_id, selector):
        raise LeaseLostError(attempt_id, 409)


async def test_a_refused_submit_intent_stops_the_run_without_clicking_or_reporting():
    driver = _Driver()
    client = _IntentRefusedClient([{"kind": "submit", "selector": "#go", "dry_run": False}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert ("click", "#go") not in driver.calls
    assert client.completed is None


class _CompleteRefusedClient(_Client):
    async def complete(self, attempt_id, status, evidence):
        raise LeaseLostError(attempt_id, 409)


async def test_a_refused_complete_ends_the_run_quietly():
    """The server dropped the outcome: the run stops instead of crashing."""
    driver = _Driver()
    client = _CompleteRefusedClient([{"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())


@pytest.mark.parametrize("status_code", [404, 409])
async def test_client_submit_intent_and_complete_raise_when_the_lease_is_gone(status_code):
    client = _http_client(status_code)
    with pytest.raises(LeaseLostError):
        await client.submit_intent("a1", "#go")
    with pytest.raises(LeaseLostError):
        await client.complete("a1", "submitted", {})
    await client.aclose()


async def test_client_sends_the_token_of_its_own_lease_on_every_call():
    seen = []

    def handler(request):
        if request.url.path == "/submission/lease":
            return httpx.Response(200, json=[{"id": "a1", "lease_token": "tok-1"}])
        seen.append((request.url.path, request.headers.get(LEASE_TOKEN_HEADER)))
        return httpx.Response(200, json={"kind": "done"})

    client = SubmissionClient("http://t", token="")
    client._http = httpx.AsyncClient(base_url="http://t", transport=httpx.MockTransport(handler))
    await client.lease("r", capacity=1)
    await client.observe("a1", {})
    await client.heartbeat("a1")
    await client.submit_intent("a1", "#go")
    await client.complete("a1", "submitted", {})
    # Another attempt this client never leased: no token to send.
    await client.heartbeat("other")
    await client.aclose()
    assert [token for _, token in seen] == ["tok-1"] * 4 + [None]


async def test_a_repeated_step_escalates_instead_of_looping():
    """The page dropped the value: typing it again and again never helps."""
    driver = _Driver()
    fill = {"kind": "fill_fields", "fills": [{"selector": "#a", "value": "one"}]}
    client = _Client([fill] * 5)
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert driver.calls.count(("fill", "#a", "one")) == 1
    assert client.completed[0] == "escalated"
    assert "did not keep" in client.completed[1]["reason"]


async def test_a_missing_pdf_escalates_instead_of_submitting_without_it():
    driver = _Driver()
    client = _Client([{"kind": "upload_file", "selector": "#cv", "artifact": "cv"}])
    client.artifact = AsyncMock(return_value=None)
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert not any(call[0] == "upload" for call in driver.calls)
    assert client.completed[0] == "escalated"
    assert "cv PDF" in client.completed[1]["reason"]


async def test_steps_that_undo_each_other_escalate_instead_of_looping():
    """Filling one dropdown cleared the other, so no two steps in a row matched."""
    driver = _Driver()
    a = {"kind": "fill_fields", "fills": [{"selector": "#a", "value": "x"}]}
    b = {"kind": "fill_fields", "fills": [{"selector": "#b", "value": "y"}]}
    client = _Client([a, b] * 5)
    await AgentLoop(client, driver, max_steps=10, submit_settle_ms=0).run(_attempt())
    assert driver.calls.count(("fill", "#a", "x")) == 1
    assert client.completed[0] == "escalated"


_DROPDOWN_PAGE = (
    '<body><label for="v">Visa?</label>'
    '<input id="v" role="combobox" aria-required="true">'
    '<label for="o">Optional</label><input id="o" role="combobox">'
    '<button id="go" type="submit">Submit application</button></body>'
)


async def test_options_of_required_dropdowns_are_read_once_and_sent():
    driver = _Driver(_DROPDOWN_PAGE)
    driver.options = AsyncMock(return_value=["Yes", "No"])
    driver.choose = AsyncMock()
    fill = {"kind": "fill_fields", "fills": [{"selector": "#v", "value": "No"}]}
    client = _Client([fill, {"kind": "submit", "selector": "#go", "dry_run": True}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    sent = {f["selector"]: f["options"] for f in client.observations[0]["fields"]}
    assert sent["#v"] == ["Yes", "No"]
    assert sent["#o"] == []
    driver.options.assert_awaited_once_with("#v")
    driver.choose.assert_awaited_once_with("#v", "No")
    assert not any(call[0] == "fill" for call in driver.calls)


async def test_an_option_that_cannot_be_chosen_escalates():
    driver = _Driver(_DROPDOWN_PAGE)
    driver.options = AsyncMock(side_effect=RuntimeError("no list"))
    driver.choose = AsyncMock(side_effect=ValueError("0 options"))
    client = _Client([{"kind": "fill_fields", "fills": [{"selector": "#v", "value": "No"}]}])
    await AgentLoop(client, driver, max_steps=5, submit_settle_ms=0).run(_attempt())
    assert client.completed[0] == "escalated"
    assert "could not be chosen" in client.completed[1]["reason"]
