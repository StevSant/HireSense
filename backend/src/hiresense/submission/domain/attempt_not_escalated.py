from __future__ import annotations

import uuid

from hiresense.submission.domain.submission_status import SubmissionStatus


class AttemptNotEscalated(Exception):
    """Only an escalated attempt can be resumed.

    Raised by `SubmissionService.resume` for any other status. Resume wipes
    the lease and the submit checkpoint and puts the attempt back in the
    queue, so on a claimed or in-progress attempt it would hand a second
    runner an application the first one may be about to submit. On a
    terminal attempt it would revive something already decided.
    """

    def __init__(self, attempt_id: uuid.UUID, status: SubmissionStatus) -> None:
        self.attempt_id = attempt_id
        self.status = status
        super().__init__(
            f"This application is {status.value}, not waiting for review, so it cannot "
            "be resumed. Refresh the review queue."
        )
