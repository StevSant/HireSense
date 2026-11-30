"""The local auto-apply runner.

A standalone client process that drives the candidate's own browser. It talks
to HireSense over HTTP only and imports nothing from any module's domain layer,
so it can run on a laptop while the backend runs anywhere.
"""

from hiresense.runner.agent_loop import AgentLoop
from hiresense.runner.browser_driver import BrowserDriver
from hiresense.runner.client import SubmissionClient
from hiresense.runner.dom_serializer import serialize_dom
from hiresense.runner.fingerprint_matches import fingerprint_matches
from hiresense.runner.normalize_field_type import normalize_field_type
from hiresense.runner.target_verification_error import TargetVerificationError

__all__ = [
    "AgentLoop",
    "BrowserDriver",
    "SubmissionClient",
    "TargetVerificationError",
    "fingerprint_matches",
    "normalize_field_type",
    "serialize_dom",
]
