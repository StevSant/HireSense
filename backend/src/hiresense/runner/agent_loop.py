from __future__ import annotations

import logging
from typing import Any

from hiresense.runner.browser_driver import BrowserDriver
from hiresense.runner.dom_serializer import serialize_dom
from hiresense.runner.fingerprint_matches import fingerprint_matches
from hiresense.runner.target_verification_error import TargetVerificationError

logger = logging.getLogger(__name__)

# How much of the final page to keep as proof of what happened.
EVIDENCE_TEXT_CHARS = 600

# How much of a label to quote back in a target-mismatch escalation reason.
MISMATCH_LABEL_CHARS = 80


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

    def __init__(self, client: Any, driver: BrowserDriver, *, max_steps: int) -> None:
        self._client = client
        self._driver = driver
        self._max_steps = max_steps

    async def run(self, attempt: dict) -> None:
        attempt_id = attempt["id"]
        await self._driver.goto(attempt["target_url"])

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
                await self._driver.fill(fill["selector"], fill["value"])
        elif kind == "click":
            await self._verify_target(action["selector"], observed)
            await self._driver.click(action["selector"])
        elif kind == "navigate":
            await self._driver.goto(action["url"])
        elif kind == "upload_file":
            path = await self._client.artifact(attempt["application_id"], action["artifact"])
            if path:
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
        await self._verify_target(action["selector"], observed)
        if not dry_run:
            await self._driver.click(action["selector"])

        evidence = {
            "dry_run": dry_run,
            "final_url": await self._driver.url(),
            "confirmation_text": (await self._driver.text())[:EVIDENCE_TEXT_CHARS],
            "submit_selector": action.get("selector"),
        }
        await self._client.complete(attempt_id, "submitted", evidence)
