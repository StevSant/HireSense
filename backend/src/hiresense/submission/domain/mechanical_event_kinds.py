from __future__ import annotations

from hiresense.submission.domain.submission_event_kind import SubmissionEventKind

# The ONLY audit-tape entries the opt-in retention sweep may delete.
#
# These are the mechanical steps the agent took to move through a form
# (go here, click that). They carry the bulk of the tape's volume and none of
# its evidentiary value. Every other kind -- FILL (what was typed), UPLOAD
# (which document went out), LLM_DECISION, ESCALATE, SUBMIT and ERROR -- answers
# "what went out under my name, and why", and is kept forever.
#
# This is an allow-list on purpose: a kind added to SubmissionEventKind later
# is kept by default until someone decides here that it is safe to prune.
MECHANICAL_EVENT_KINDS: frozenset[SubmissionEventKind] = frozenset(
    {SubmissionEventKind.NAVIGATE, SubmissionEventKind.CLICK}
)
