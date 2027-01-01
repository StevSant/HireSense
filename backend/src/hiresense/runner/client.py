from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

import httpx

from hiresense.runner.lease_lost_error import LeaseLostError
from hiresense.runner.lease_token_header import LEASE_TOKEN_HEADER

logger = logging.getLogger(__name__)

# Answers meaning "this attempt is no longer yours": stop the run.
_LEASE_LOST_STATUSES = frozenset({404, 409})

_ARTIFACT_PATHS = {
    "cv": "cv.pdf",
    "cover_letter": "cover-letter.pdf",
}


class SubmissionClient:
    """Thin HTTP client for the backend's /submission surface.

    The runner's only dependency on HireSense. It imports nothing from any
    module's domain layer, which is what lets it run as a separate process on
    the candidate's own machine.

    Fencing (#277): `lease` remembers the token the server issued with each
    attempt, and every later call for that attempt sends it back. Once the
    lease is no longer this client's -- the sweep reclaimed it and maybe gave
    it to another runner, or a human took the attempt over -- the server
    answers 409 and the call raises LeaseLostError. An attempt this client
    never leased has no token, so every call for it is refused too.
    """

    def __init__(self, base_url: str, token: str, *, timeout: float = 60.0) -> None:
        self._base = base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._http = httpx.AsyncClient(base_url=self._base, headers=headers, timeout=timeout)
        self._lease_tokens: dict[str, str] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def lease(self, runner_id: str, capacity: int) -> list[dict]:
        resp = await self._http.post(
            "/submission/lease", json={"runner_id": runner_id, "capacity": capacity}
        )
        resp.raise_for_status()
        attempts = resp.json()
        for attempt in attempts:
            token = attempt.get("lease_token")
            if token:
                self._lease_tokens[str(attempt["id"])] = str(token)
        return attempts

    def _fenced(self, attempt_id: str) -> dict[str, str]:
        """The header proving which lease a call acts under. Empty when this
        client holds no lease on the attempt; the server then refuses."""
        token = self._lease_tokens.get(str(attempt_id))
        return {LEASE_TOKEN_HEADER: token} if token else {}

    def _raise_if_lease_lost(self, attempt_id: str, resp: httpx.Response) -> None:
        if resp.status_code in _LEASE_LOST_STATUSES:
            raise LeaseLostError(attempt_id, resp.status_code)

    async def observe(self, attempt_id: str, observation: dict) -> dict:
        """Ask the server for the next action. Raises LeaseLostError on 409/404
        (the attempt is no longer this runner's: stop); any other failure
        raises as before."""
        resp = await self._http.post(
            f"/submission/attempts/{attempt_id}/observe",
            json={"observation": observation},
            headers=self._fenced(attempt_id),
        )
        self._raise_if_lease_lost(attempt_id, resp)
        resp.raise_for_status()
        return resp.json()

    async def heartbeat(self, attempt_id: str) -> None:
        """Renew the lease. Raises LeaseLostError when the server says the
        attempt is no longer this runner's (409) or no longer exists (404):
        the caller must stop. A transport error or any other failure is only
        logged -- a missed beat is not fatal, and the submit checkpoint, not
        the heartbeat, is what guards the click."""
        try:
            resp = await self._http.post(
                f"/submission/attempts/{attempt_id}/heartbeat", headers=self._fenced(attempt_id)
            )
        except httpx.HTTPError:  # noqa: PERF203 - a missed beat is not fatal
            logger.warning("runner: heartbeat failed for %s", attempt_id)
            return
        self._raise_if_lease_lost(attempt_id, resp)
        if resp.is_error:
            logger.warning(
                "runner: heartbeat for %s returned HTTP %d", attempt_id, resp.status_code
            )

    async def submit_intent(self, attempt_id: str, selector: str) -> None:
        """Record the submit checkpoint. Raises unless the server confirmed it:
        the caller must not click submit without that confirmation.
        LeaseLostError when the lease is no longer this runner's."""
        resp = await self._http.post(
            f"/submission/attempts/{attempt_id}/submit-intent",
            json={"selector": selector},
            headers=self._fenced(attempt_id),
        )
        self._raise_if_lease_lost(attempt_id, resp)
        resp.raise_for_status()

    async def complete(self, attempt_id: str, status: str, evidence: dict[str, Any]) -> None:
        """Report the outcome. LeaseLostError when the lease is no longer this
        runner's: the server dropped the outcome and changed nothing."""
        resp = await self._http.post(
            f"/submission/attempts/{attempt_id}/complete",
            json={"status": status, "evidence": evidence},
            headers=self._fenced(attempt_id),
        )
        self._raise_if_lease_lost(attempt_id, resp)
        resp.raise_for_status()
        self._lease_tokens.pop(str(attempt_id), None)

    async def artifact(self, application_id: str, kind: str) -> str | None:
        """Download a generated PDF to a temp file for the browser to attach.

        Browsers forbid setting a file input's value from script, so the file
        genuinely has to exist on disk before Playwright can attach it.
        """
        suffix = _ARTIFACT_PATHS.get(kind)
        if suffix is None:
            return None
        try:
            resp = await self._http.get(f"/applications/{application_id}/{suffix}")
            resp.raise_for_status()
        except httpx.HTTPError:
            logger.exception("runner: could not download %s for %s", kind, application_id)
            return None

        # The form shows the employer this file's name, so the application id
        # goes in the folder and the file itself gets a plain name.
        target = Path(tempfile.gettempdir()) / f"hiresense_{application_id}" / suffix
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(resp.content)
        return str(target)
