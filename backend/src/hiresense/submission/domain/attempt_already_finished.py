from __future__ import annotations

import uuid

from hiresense.submission.domain.submission_status import SubmissionStatus


class AttemptAlreadyFinished(Exception):
    """The attempt already reached a terminal status, so it cannot be abandoned.

    Raised by `SubmissionService.abandon`. Abandoning used to rewrite the whole
    row from an earlier read, unconditionally, so it could turn an attempt a
    runner had just finished as `submitted` into `abandoned` and hide that the
    application was sent (#277).
    """

    def __init__(self, attempt_id: uuid.UUID, status: SubmissionStatus) -> None:
        self.attempt_id = attempt_id
        self.status = status
        super().__init__(
            f"This application is already {status.value}, so it cannot be abandoned. "
            "Refresh the review queue."
        )
