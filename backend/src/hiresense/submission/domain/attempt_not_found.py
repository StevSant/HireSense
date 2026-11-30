from __future__ import annotations

import uuid


class AttemptNotFound(ValueError):
    """No submission attempt has this id.

    A `ValueError` so the routes that already map a `ValueError` to 404 keep
    working. The runner-facing `observe` route catches this class only: a
    broad `except ValueError` there also caught a malformed form-agent action
    (a pydantic `ValidationError` is a `ValueError`) and answered 404, so the
    runner stopped silently and the attempt sat in progress until the lease
    sweep (#277).
    """

    def __init__(self, attempt_id: uuid.UUID) -> None:
        self.attempt_id = attempt_id
        super().__init__(f"Submission attempt {attempt_id} not found")
