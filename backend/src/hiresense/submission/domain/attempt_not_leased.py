from __future__ import annotations

import uuid


class AttemptNotLeased(Exception):
    """The attempt is not held by a live runner lease.

    Raised by `SubmissionService.record_submit_intent` when the attempt is no
    longer claimed or in progress, or its lease has already expired. The runner
    must not click submit then: the lease sweep may already have handed the
    attempt back to the queue, or a human may have taken it over.

    Also raised by `heartbeat` and `observe` when the attempt is no longer
    claimed or in progress; the runner stops working on it.
    """

    def __init__(self, attempt_id: uuid.UUID) -> None:
        self.attempt_id = attempt_id
        super().__init__(
            f"Submission attempt {attempt_id} is not under a live runner lease; "
            "stop working on it and do not submit it"
        )
