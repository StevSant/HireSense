from __future__ import annotations

from hiresense.submission.domain.submission_event_kind import SubmissionEventKind

# The ONLY audit-tape entries the opt-in retention sweep may delete.
#
# NAVIGATE is the one purely mechanical step (go to this URL): it carries
# volume and no evidentiary value. Every other kind is kept forever, CLICK
# included -- a click can tick a consent checkbox, and that is part of "what
# went out under my name, and why" just as FILL, UPLOAD, LLM_DECISION, DONE,
# ESCALATE, SUBMIT and ERROR are.
#
# This is an allow-list on purpose: a kind added to SubmissionEventKind later
# is kept by default until someone decides here that it is safe to prune.
MECHANICAL_EVENT_KINDS: frozenset[SubmissionEventKind] = frozenset({SubmissionEventKind.NAVIGATE})
