from __future__ import annotations

import re

# "us" and "we" are matched in lowercase only, so "the US" is not the employer.
_THIS_JOB = re.compile(
    r"(?i:\b(this|our|your) (company|organi[sz]ation|role|position|job|team|country)\b|"
    r"\b(our|here)\b|\bthe (company|role|position)\b|\best[ea] (empresa|puesto|cargo)\b|"
    r"\bnuestr[oa]s?\b)|\b(us|we)\b"
)


def is_about_this_job(label: str) -> bool:
    """True when the same words mean something else on another employer's form.

    "Have you worked for this company?" has a new answer for every company, so
    an answer saved for one must never be reused for the next.
    """
    return _THIS_JOB.search(label) is not None
