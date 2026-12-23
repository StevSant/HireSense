from __future__ import annotations

# Opening words of the placeholder question an escalation gets when the agent
# named only fields that have no label (see `unlabelled_fields_question`).
#
# Escalated fields double as answer-bank keys: `resume` writes each reply to
# the screening-answer bank keyed by its question. The placeholder is not a
# question any form asks, so `resume` recognises it by this prefix and never
# writes it to the bank. The review queue in the frontend matches it too.
UNLABELLED_FIELDS_QUESTION_PREFIX = "[Unlabelled form fields]"
