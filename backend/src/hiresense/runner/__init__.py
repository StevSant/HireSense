"""The local auto-apply runner.

A standalone client process that drives the candidate's own browser. It talks
to HireSense over HTTP only and imports nothing from any module's domain layer,
so it can run on a laptop while the backend runs anywhere.

Safety rule: whenever the runner is in doubt it escalates to a human, never
proceeds. Challenges are detected in two places -- the DOM serializer (serialized
light DOM) and `PlaywrightDriver.challenge_present()` (frames, open shadow
roots, rendered geometry) -- and every selector is re-verified against the live
page before it is filled or clicked.

Before a LIVE submit click the runner records a server-side checkpoint
(`/submit-intent`) and does not click unless the server confirmed it. If the
runner then dies before `/complete`, the lease sweep escalates the attempt
(`submit_clicked: true`) instead of handing it to another runner, which would
submit the application twice. Dry-run never records it.

Every call made under a lease carries the lease's fencing token (header
`X-Lease-Token`, issued fresh per lease). A runner that stalled until its lease
was swept and handed to another runner -- even one with the same runner id --
gets 409 on its heartbeat, observe, submit-intent and complete, raises
LeaseLostError and stops without touching the page again.

Known limits (tracked in #254), all of which fail in the direction of
proceeding on a page a human should have taken over:

* Closed shadow roots (`attachShadow({mode: "closed"})`) are unreachable by any
  client-side means. A widget rendered into one is invisible to both detectors.
  Frames inside a closed root are still enumerated, so a captcha FRAME from a
  recognised host is caught; a plain-DOM widget is not.
* Cross-origin frame contents cannot be read. Frame URLs are matched against
  `CAPTCHA_FRAME_HOSTS`, so a self-hosted or white-labelled vendor whose frame
  URL matches none of them goes unseen.
* A challenge that appears only after the submit click cannot be prevented,
  only noticed: a live submit whose control does not leave the page within
  `APPLY_AGENT_SUBMIT_CONFIRM_MS`, or after which a challenge is visible,
  escalates instead of reporting "submitted".

Do not "fix" these with a raw page-source substring scan for recaptcha or
turnstile: that is what #248 removed, because Greenhouse ships a reCAPTCHA key
in a config blob on every job page and every posting escalated.
"""

from hiresense.runner.agent_loop import AgentLoop
from hiresense.runner.browser_driver import BrowserDriver
from hiresense.runner.client import SubmissionClient
from hiresense.runner.dom_serializer import serialize_dom
from hiresense.runner.fingerprint_matches import fingerprint_matches
from hiresense.runner.lease_lost_error import LeaseLostError
from hiresense.runner.lease_token_header import LEASE_TOKEN_HEADER
from hiresense.runner.normalize_field_type import normalize_field_type
from hiresense.runner.target_verification_error import TargetVerificationError

__all__ = [
    "AgentLoop",
    "LEASE_TOKEN_HEADER",
    "BrowserDriver",
    "LeaseLostError",
    "SubmissionClient",
    "TargetVerificationError",
    "fingerprint_matches",
    "normalize_field_type",
    "serialize_dom",
]
