from __future__ import annotations

# Why `observe` escalated an attempt whose form agent produced an action that
# could not be built (#277). Generic on purpose: the validation error itself
# can quote model output, which may carry the candidate's data, so it goes to
# the server log, not to the review queue or the escalation email.
MALFORMED_AGENT_ACTION_REASON = (
    "The form agent produced a next step for this page that could not be used, so "
    "nothing more was done on the form. Resume to let it try again, or apply manually."
)
