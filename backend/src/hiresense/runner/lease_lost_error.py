from __future__ import annotations


class LeaseLostError(RuntimeError):
    """The server says this runner no longer holds the attempt.

    Raised by every `SubmissionClient` call made under a lease (heartbeat,
    observe, submit-intent, complete) on a 409 -- the attempt is no longer
    claimed or in progress (a human resumed or abandoned it, or the lease
    sweep moved it), or its lease is not this runner's any more (the sweep
    re-leased it to another runner, #277) -- or a 404 (it no longer exists).
    The run must stop without acting on the page or reporting an outcome:
    whatever the runner did next would be done to an attempt that is no
    longer its own.
    """

    def __init__(self, attempt_id: str, status_code: int) -> None:
        super().__init__(f"Runner no longer holds attempt {attempt_id} (HTTP {status_code})")
        self.attempt_id = attempt_id
        self.status_code = status_code
