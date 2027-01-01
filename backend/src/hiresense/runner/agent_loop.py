from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import urldefrag

from hiresense.runner.browser_driver import BrowserDriver
from hiresense.runner.dom_serializer import serialize_dom
from hiresense.runner.fingerprint_matches import fingerprint_matches
from hiresense.runner.lease_lost_error import LeaseLostError
from hiresense.runner.target_verification_error import TargetVerificationError

logger = logging.getLogger(__name__)

# How much of the final page to keep as proof of what happened.
EVIDENCE_TEXT_CHARS = 600

# How much of a label to quote back in a target-mismatch escalation reason.
MISMATCH_LABEL_CHARS = 80

# Evidence key telling the server that a live submit click happened before this
# escalation. The server refuses to re-run such an attempt without an explicit
# confirmation, because the application may already have been sent.
SUBMIT_CLICKED_KEY = "submit_clicked"


class AgentLoop:
    """Drives one submission attempt in the browser.

    Deliberately thin. Every decision -- what to type, whether to submit,
    whether to give up -- is made by the backend; this loop only executes the
    action it is handed and reports what it saw. That keeps the LLM key, the
    candidate's profile, and the grounding rule inside the server.

    The one judgement the loop does make is a refusal: before it types, uploads
    or clicks, it proves the action's selector still resolves to the field it
    observed (see `_verify_target`), and escalates when it cannot.
    """

    def __init__(
        self,
        client: Any,
        driver: BrowserDriver,
        *,
        max_steps: int,
        submit_settle_ms: int,
    ) -> None:
        self._client = client
        self._driver = driver
        self._max_steps = max_steps
        self._submit_settle_ms = submit_settle_ms

    async def run(self, attempt: dict) -> None:
        """Drive one attempt to an outcome.

        Stops -- without touching the page again or reporting anything -- as
        soon as any server call says the lease is gone (LeaseLostError): a
        human took the attempt over, or the sweep reclaimed it and maybe gave
        it to another runner. Whatever this runner did next would be done to
        an attempt that is no longer its own (#277).
        """
        try:
            await self._run(attempt)
        except LeaseLostError as exc:
            logger.warning("runner: stopping attempt %s: %s", attempt["id"], exc)

    async def _run(self, attempt: dict) -> None:
        attempt_id = attempt["id"]
        await self._driver.goto(attempt["target_url"])

        entered: set[tuple[str, str]] = set()
        known_options: dict[str, list[str]] = {}
        for step in range(self._max_steps):
            observation = serialize_dom(
                await self._driver.html(),
                url=await self._driver.url(),
                title=await self._driver.title(),
            )
            # The serializer only sees serialized HTML. Ask the driver about the
            # places it cannot reach -- shadow roots and cross-origin frames --
            # so a challenge rendered there still stops the run.
            if not observation["captcha_detected"] and await self._challenge_present():
                observation["captcha_detected"] = True
            if not observation["captcha_detected"]:
                await self._add_options(observation, known_options)
            observed = self._index_fields(observation)
            action = await self._client.observe(attempt_id, observation)
            kind = action.get("kind")

            if kind == "escalate":
                # The server already moved the attempt to `escalated`; the
                # human owns it now.
                logger.info("runner: attempt %s escalated: %s", attempt_id, action.get("reason"))
                return

            if kind == "done":
                await self._client.complete(attempt_id, "submitted", action.get("evidence", {}))
                return

            try:
                if kind == "submit":
                    await self._submit(attempt_id, action, observed)
                    return
                entries = self._entries(action)
                repeated = entries & entered
                if repeated:
                    raise TargetVerificationError(
                        min(repeated)[0],
                        "The page did not keep what the agent entered, so it asked "
                        "for the same entry twice",
                    )
                # A click may open another page that reuses the same selectors.
                entered = set() if kind == "click" else entered | entries
                if kind in ("click", "navigate"):
                    known_options = {}
                await self._perform(attempt, action, observed)
            except TargetVerificationError as exc:
                await self._escalate(attempt_id, exc)
                return
            await self._client.heartbeat(attempt_id)

        logger.warning("runner: attempt %s hit the %d-step ceiling", attempt_id, self._max_steps)
        await self._client.complete(
            attempt_id,
            "failed",
            {"reason": f"Exceeded the {self._max_steps}-step ceiling without reaching submit"},
        )

    async def _challenge_present(self) -> bool:
        """Driver-side captcha check. Fails CLOSED.

        A probe that cannot answer is treated as "challenge present", so the
        attempt escalates to a human rather than proceeding to type the
        candidate's data into a page we could not verify.
        """
        try:
            return bool(await self._driver.challenge_present())
        except Exception:  # noqa: BLE001 - unverified means escalate, not proceed
            logger.exception("runner: challenge probe failed; escalating to be safe")
            return True

    async def _add_options(self, observation: dict, known: dict[str, list[str]]) -> None:
        """Write in the options of required dropdowns that list them only when open.

        Each dropdown is opened once per page. One that cannot be read is sent
        without options, which leaves it to the candidate.
        """
        for field in observation["fields"]:
            if field["field_type"] != "combobox" or not field["required"]:
                continue
            if field["current_value"] or field["options"]:
                continue
            selector = field["selector"]
            if selector not in known:
                try:
                    known[selector] = await self._driver.options(selector)
                except Exception:  # noqa: BLE001 - unreadable means ask the candidate
                    logger.exception("runner: could not read the options of %r", selector)
                    known[selector] = []
            field["options"] = known[selector]

    async def _enter(self, selector: str, value: str, field_type: str) -> None:
        if field_type not in ("select", "combobox"):
            await self._driver.fill(selector, value)
            return
        try:
            await self._driver.choose(selector, value)
        except Exception as exc:  # noqa: BLE001 - not chosen means escalate, not guess
            logger.exception("runner: could not choose an option in %r", selector)
            raise TargetVerificationError(
                selector, f"The option {value!r} could not be chosen in this dropdown"
            ) from exc

    @staticmethod
    def _entries(action: dict) -> set[tuple[str, str]]:
        """What an action puts on the page, as (selector, value or document)."""
        if action.get("kind") == "upload_file":
            return {(action["selector"], action["artifact"])}
        if action.get("kind") == "fill_fields":
            return {(fill["selector"], fill["value"]) for fill in action["fills"]}
        return set()

    @staticmethod
    def _index_fields(observation: dict) -> dict[str, list[dict]]:
        """Group the observed fields by selector.

        A list per selector, not a single field: two observed fields sharing a
        selector is itself the defect the target check exists to catch, and
        collapsing them here would hide it.
        """
        index: dict[str, list[dict]] = {}
        for field in observation.get("fields", []):
            index.setdefault(str(field.get("selector") or ""), []).append(field)
        return index

    async def _verify_target(self, selector: str, observed: dict[str, list[dict]]) -> None:
        """Prove `selector` still points at the field it was derived from.

        Runs immediately before every fill, upload, click and submit. Any doubt
        raises TargetVerificationError, which escalates the attempt. A valid,
        unique selector that resolves to the WRONG element is otherwise
        indistinguishable from a correct one -- Playwright's strict mode only
        rejects ambiguous selectors -- and acting on it types the candidate's
        data into a different field, or presses a different button.

        The expected fingerprint (label + field type) is the one this runner
        serialized and sent to the server for this step. The server can only
        echo observed selectors back, so a selector absent from the observation
        is itself a reason to stop.
        """
        candidates = observed.get(selector, [])
        if len(candidates) != 1:
            raise TargetVerificationError(
                selector,
                f"Selector {selector!r} matched {len(candidates)} observed fields, "
                "so the runner cannot tell which field the action targets",
            )
        expected = candidates[0]
        try:
            live = await self._driver.describe_target(selector)
        except Exception as exc:  # noqa: BLE001 - unverified means escalate, not proceed
            logger.exception("runner: could not resolve %r; escalating to be safe", selector)
            raise TargetVerificationError(
                selector, f"Selector {selector!r} could not be resolved in the browser"
            ) from exc

        count = live.get("count")
        if count != 1:
            raise TargetVerificationError(
                selector,
                f"Selector {selector!r} resolves to {count} elements on the live page, not 1",
            )

        expected_label = str(expected.get("label") or "")
        expected_type = str(expected.get("field_type") or "")
        live_label = str(live.get("label") or "")
        live_type = str(live.get("field_type") or "")
        if not fingerprint_matches(
            expected_label=expected_label,
            expected_type=expected_type,
            live_label=live_label,
            live_type=live_type,
        ):
            shown = " ".join(live_label.split())[:MISMATCH_LABEL_CHARS]
            raise TargetVerificationError(
                selector,
                f"Selector {selector!r} no longer points at the observed field: expected "
                f"{expected_type} {expected_label[:MISMATCH_LABEL_CHARS]!r}, found "
                f"{live_type} {shown!r}",
            )

    async def _escalate(self, attempt_id: str, exc: TargetVerificationError) -> None:
        """Hand the attempt to a human with the reason the runner refused."""
        logger.warning("runner: attempt %s escalated: %s", attempt_id, exc.reason)
        await self._client.complete(
            attempt_id,
            "escalated",
            {"reason": exc.reason, "fields": [exc.selector]},
        )

    async def _perform(self, attempt: dict, action: dict, observed: dict[str, list[dict]]) -> None:
        kind = action.get("kind")
        if kind == "fill_fields":
            # Verified one at a time, right before each fill: typing into one
            # field can make a page re-render its neighbours.
            for fill in action.get("fills", []):
                await self._verify_target(fill["selector"], observed)
                field_type = observed[fill["selector"]][0]["field_type"]
                await self._enter(fill["selector"], fill["value"], field_type)
        elif kind == "click":
            await self._verify_target(action["selector"], observed)
            await self._driver.click(action["selector"])
        elif kind == "navigate":
            await self._driver.goto(action["url"])
        elif kind == "upload_file":
            path = await self._client.artifact(attempt["application_id"], action["artifact"])
            if not path:
                raise TargetVerificationError(
                    action["selector"],
                    f"The {action['artifact']} PDF for this application could not be "
                    "downloaded, so there was nothing to attach",
                )
            await self._verify_target(action["selector"], observed)
            await self._driver.upload(action["selector"], path)
        else:  # pragma: no cover - the union is closed server-side
            logger.warning("runner: unknown action %r", kind)

    async def _submit(self, attempt_id: str, action: dict, observed: dict[str, list[dict]]) -> None:
        """Click submit -- or, in dry-run, deliberately do not.

        The dry-run branch is the whole safety story of the rollout: everything
        else in the run is identical, so the audit tape a candidate reviews
        before arming the agent is the tape they would have gotten live. That
        includes the target check: a submit selector that would have pressed
        the wrong button escalates in dry-run too, before anyone arms it.
        """
        dry_run = bool(action.get("dry_run", True))
        selector = action["selector"]
        await self._verify_target(selector, observed)
        doubt = None
        if not dry_run:
            pre_click_url = await self._driver.url()
            form_selectors = [s for s in observed if s and s != selector]
            if not await self._record_submit_intent(attempt_id, selector):
                return
            await self._driver.click(selector)
            doubt = await self._post_submit_doubt(selector, pre_click_url, form_selectors)

        evidence = {
            "dry_run": dry_run,
            "final_url": await self._driver.url(),
            "confirmation_text": (await self._driver.text())[:EVIDENCE_TEXT_CHARS],
            "submit_selector": selector,
        }
        if doubt is not None:
            logger.warning("runner: attempt %s escalated after submit: %s", attempt_id, doubt)
            evidence.update({"reason": doubt, "fields": [selector], SUBMIT_CLICKED_KEY: True})
            await self._client.complete(attempt_id, "escalated", evidence)
            return
        await self._client.complete(attempt_id, "submitted", evidence)

    async def _record_submit_intent(self, attempt_id: str, selector: str) -> bool:
        """Tell the server a live submit click is next. True once it confirmed.

        The checkpoint is what keeps a crash between the click and `/complete`
        from submitting the application twice: the server escalates an expired
        lease that carries it instead of handing the attempt to another runner.
        So no confirmation, no click. The run stops WITHOUT completing the
        attempt: a refusal (409) means the attempt is no longer this runner's
        to report on, and on any other failure the lease sweep decides --
        re-queue if the checkpoint never landed, escalate if it did.
        """
        try:
            await self._client.submit_intent(attempt_id, selector)
        except LeaseLostError:
            # Not ours any more: stop the whole run, not just the click.
            raise
        except Exception:  # noqa: BLE001 - unconfirmed means do not click
            logger.exception(
                "runner: could not record the submit checkpoint for %s; not clicking submit",
                attempt_id,
            )
            return False
        return True

    async def _post_submit_doubt(
        self, selector: str, pre_click_url: str, form_selectors: list[str]
    ) -> str | None:
        """Why the click may not have submitted, or None when it clearly did.

        Reporting every click as "submitted" hid two real outcomes: a form that
        stayed put (validation errors, an invisible captcha rejecting the token)
        and a challenge that only appears once submit is pressed. Both now go
        to a human instead. Only a positive signal counts as landed (see
        `_submit_landed`); anything short of that is doubt.

        The reason tells the reviewer to check the employer's site before
        resuming, because the application may in fact have gone through and
        resuming runs the form again.
        """
        try:
            left_form = await self._submit_landed(selector, pre_click_url, form_selectors)
        except Exception:  # noqa: BLE001 - unverified means escalate, not report success
            logger.exception("runner: could not confirm the submit landed")
            left_form = False
        if await self._challenge_present():
            return (
                "A captcha or identity challenge appeared (or could not be ruled out) "
                "after submit was clicked. "
                "Check the employer's site before resuming - the application may "
                "not have been sent, and resuming fills the form again."
            )
        if not left_form:
            return (
                "Submit was clicked but the form did not leave the page, so the "
                "submission could not be confirmed (validation errors or a rejected "
                "captcha are likely). Check the employer's site before resuming - "
                "resuming fills the form again."
            )
        return None

    async def _submit_landed(
        self, selector: str, pre_click_url: str, form_selectors: list[str]
    ) -> bool:
        """True only on a positive signal that the submission landed.

        The submit control detaching is necessary but not enough: an SPA that
        swaps the button for a spinner while the request is in flight detaches
        it, then re-renders the form with validation or server errors. So after
        the detach the loop waits a settle window and then requires:

        - the submit control is STILL absent (a server-rendered error page at a
          new URL brings it back, so this applies even when the URL changed); and
        - either the URL changed from the pre-click URL (fragment ignored), or
          every other field observed on the form is gone too.

        Errors propagate; the caller reports them as doubt.
        """
        if not await self._driver.control_detached(selector):
            return False
        await asyncio.sleep(self._submit_settle_ms / 1000)
        if await self._present(selector):
            logger.info("runner: submit control %r came back after detaching", selector)
            return False
        if self._without_fragment(await self._driver.url()) != self._without_fragment(
            pre_click_url
        ):
            return True
        for field_selector in form_selectors:
            if await self._present(field_selector):
                logger.info("runner: form field %r still on the page after submit", field_selector)
                return False
        return True

    async def _present(self, selector: str) -> bool:
        """True when `selector` matches anything on the live page."""
        return (await self._driver.describe_target(selector)).get("count") != 0

    @staticmethod
    def _without_fragment(url: str) -> str:
        return urldefrag(url or "").url
