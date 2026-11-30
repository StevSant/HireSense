from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from hiresense.submission.domain import PageObservation, SubmissionAttempt, SubmissionStatus


class LeaseRequest(BaseModel):
    runner_id: str = Field(min_length=1, max_length=64)
    capacity: int = Field(default=1, ge=1, le=20)


class LeasedAttempt(SubmissionAttempt):
    """An attempt as `/lease` hands it to a runner: with its fencing token.

    `SubmissionAttempt` keeps `lease_token` out of every other response; only
    the runner that just claimed the attempt is given it, and it must send it
    back (header `X-Lease-Token`) on every later call for the attempt.
    """

    lease_token: str | None = None


class ObserveRequest(BaseModel):
    observation: PageObservation


class CompleteRequest(BaseModel):
    status: SubmissionStatus
    evidence: dict[str, Any] = Field(default_factory=dict)


class SubmitIntentRequest(BaseModel):
    # The submit control the runner is about to click, for the audit tape. Not
    # length-capped: observed selectors are not either, and a positional CSS
    # path can be long; a 422 here would block a legitimate submit.
    selector: str = Field(min_length=1)


class ResumeRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)
    # Required to resume an attempt that escalated AFTER submit was clicked:
    # the application may already have been sent, and resuming submits again.
    confirm_resubmit: bool = False


class EnqueueRequest(BaseModel):
    application_id: uuid.UUID
    job_id: str
    packet_id: uuid.UUID | None = None
    channel: str = "unknown"
    target_url: str
