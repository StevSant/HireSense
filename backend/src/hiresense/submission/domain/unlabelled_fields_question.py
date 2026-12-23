from __future__ import annotations

from hiresense.submission.domain.unlabelled_fields_question_prefix import (
    UNLABELLED_FIELDS_QUESTION_PREFIX,
)


def unlabelled_fields_question(reason: str) -> str:
    """The question shown when every field the agent escalated is unlabelled.

    Dropping unlabelled fields (they have no question to key an answer on)
    could leave an escalation with nothing to answer: the review queue showed
    an empty form and resume went through without a human saying anything.
    This placeholder keeps one question, quoting the agent's reason, so the
    reviewer has to look at the form and reply before the attempt runs again.
    It starts with UNLABELLED_FIELDS_QUESTION_PREFIX, which keeps the reply
    out of the answer bank.
    """
    quoted = " ".join(reason.split()) or "no reason given"
    return (
        f"{UNLABELLED_FIELDS_QUESTION_PREFIX} The agent could not fill some fields on "
        f'the employer\'s form, and they have no label to ask you about. Its reason: "{quoted}". '
        "Open the form, check those fields, and note here what you found. This note is "
        "not saved to your profile."
    )
