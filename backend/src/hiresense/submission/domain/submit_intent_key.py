from __future__ import annotations

# Evidence key holding the server-side submit checkpoint: the ISO timestamp at
# which the runner announced it was about to click a LIVE submit control.
#
# It covers the one moment the server cannot otherwise see: a runner that dies
# between the click and `/complete`. Without it, the expired lease would return
# the attempt to the queue and the next runner would submit the same
# application again. With it, the lease sweep escalates the attempt instead
# (see `SubmissionService.sweep_expired`). Dry-run never sets it.
SUBMIT_INTENT_KEY = "submit_intent_at"
