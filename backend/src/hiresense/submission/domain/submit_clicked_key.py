from __future__ import annotations

# Evidence key meaning "a live submit click may already have reached the
# employer". Set by the runner when it escalates AFTER clicking a live submit
# control, and by the server when a runner dies after its submit checkpoint.
# `SubmissionService.resume` refuses to re-queue such an attempt without an
# explicit confirmation. Part of the runner wire contract (see
# runner.agent_loop.SUBMIT_CLICKED_KEY).
SUBMIT_CLICKED_KEY = "submit_clicked"
