from __future__ import annotations

import uuid


class ResubmitConfirmationRequired(Exception):
    """Resuming this attempt could submit the application a second time.

    Raised by `SubmissionService.resume` when the attempt escalated AFTER the
    runner clicked a live submit control. The application may already be with
    the employer, and resuming re-runs the form, so it is refused unless the
    caller explicitly confirms they checked and want it sent again.
    """

    def __init__(self, attempt_id: uuid.UUID) -> None:
        self.attempt_id = attempt_id
        super().__init__(
            "Submit was already clicked on the employer's form for this attempt, so the "
            "application may have been sent. Check the employer's site: if it went "
            "through, mark the application applied; if not, apply manually or choose "
            "Don't apply. Resuming would fill and submit the form again, so it needs "
            "explicit confirmation (confirm_resubmit=true)."
        )
