from __future__ import annotations

import uuid


class AttemptChangedWhileResuming(Exception):
    """The attempt kept changing while a human resumed it.

    Raised by `SubmissionService.resume` when its compare-and-set re-queue
    keeps missing although the attempt is still escalated: something else
    (a late runner report, another resume) rewrote it in between, twice.
    Nothing was re-queued. Unlike `AttemptNotEscalated`, the attempt is still
    waiting for review; the human should refresh, check what changed, and
    resume again (#277).
    """

    def __init__(self, attempt_id: uuid.UUID) -> None:
        self.attempt_id = attempt_id
        super().__init__(
            "This application changed while you were resuming it, so it was not "
            "re-queued. Refresh the review queue and try again."
        )
