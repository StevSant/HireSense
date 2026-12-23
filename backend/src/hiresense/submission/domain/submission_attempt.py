from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from hiresense.submission.domain.submission_status import SubmissionStatus
from hiresense.submission.domain.submit_clicked_key import SUBMIT_CLICKED_KEY
from hiresense.submission.domain.submit_intent_key import SUBMIT_INTENT_KEY


class SubmissionAttempt(BaseModel):
    """One attempt to submit one application to one employer form."""

    id: uuid_mod.UUID | None = None
    application_id: uuid_mod.UUID
    job_id: str
    packet_id: uuid_mod.UUID | None = None
    channel: str
    target_url: str
    status: SubmissionStatus = SubmissionStatus.QUEUED
    attempt_no: int = 1
    escalation_reason: str | None = None
    escalated_fields: list[str] = Field(default_factory=list)
    runner_id: str | None = None
    claimed_at: datetime | None = None
    lease_expires_at: datetime | None = None
    # Fencing token for the current lease (#277): a fresh value per lease,
    # cleared whenever the lease ends. Every runner call after the lease must
    # present it, so a stalled runner whose lease was swept and handed to
    # another cannot act on the attempt again. Excluded from every API
    # response except the lease itself (`LeasedAttempt`).
    lease_token: str | None = Field(default=None, exclude=True)
    evidence: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}

    @property
    def may_have_been_submitted(self) -> bool:
        """True once a live submit click happened, or may have.

        Either marker counts: `submit_clicked` (the runner escalated after
        clicking, or the sweep found it lost after its checkpoint) or the
        submit checkpoint itself (the runner announced the click). Such an
        attempt may already be with the employer, which changes what the
        reviewer must do first -- see `SubmissionService.resume` and the
        escalation email.
        """
        return bool(self.evidence.get(SUBMIT_CLICKED_KEY) or self.evidence.get(SUBMIT_INTENT_KEY))
