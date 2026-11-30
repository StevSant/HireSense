from __future__ import annotations

from typing import Any

# A single escalation email should be scannable, not exhaustive. Beyond this
# the message just says how many more are waiting.
MAX_LISTED = 10


def render_submission_escalation_email(attempts: list[Any]) -> tuple[str, str]:
    """Render an auto-apply escalation alert into (subject, plain-text body).

    Escalations are the manual fallback path, and they come in two kinds that
    need different words:

    - Before the submit click (an answer the agent could not ground, a
      misdirected selector): nothing has gone out, and answering is what lets
      the attempt continue.
    - After the submit click, or after the runner announced it (an unconfirmed
      submit, a runner lost mid-submit): the form MAY already have been sent.
      The reviewer must check the employer's site first, and nothing about
      answers being saved applies.

    An attempt says which kind it is through `may_have_been_submitted`
    (SubmissionAttempt). One email can carry both kinds, so the subject is only
    "before applying" when every attempt is pre-click. Each attempt's reason is
    listed so the candidate can decide without opening the app.
    """
    sent = [a for a in attempts if _may_have_been_submitted(a)]
    paused = [a for a in attempts if not _may_have_been_submitted(a)]
    count = len(attempts)
    noun = "application" if count == 1 else "applications"
    verb = "needs" if count == 1 else "need"
    if sent:
        subject = f"HireSense: {count} {noun} {verb} your attention"
    else:
        subject = f"HireSense: {count} {noun} {verb} your answer before applying"

    lines: list[str] = []
    budget = MAX_LISTED
    if sent:
        lines += _submitted_intro(len(sent))
        budget = _list(lines, sent, budget)
    if paused:
        if lines:
            lines.append("")
        lines += _paused_intro(len(paused))
        _list(lines, paused, budget)
        lines += [
            "",
            "Open HireSense to answer these. Answers you give are saved to your "
            "profile, so the same question will not be asked again.",
        ]
    return subject, "\n".join(lines)


def _may_have_been_submitted(attempt: Any) -> bool:
    return bool(getattr(attempt, "may_have_been_submitted", False))


def _submitted_intro(count: int) -> list[str]:
    noun = "application" if count == 1 else "applications"
    return [
        f"Auto-apply clicked submit on the employer's form for {count} {noun} but "
        "could not confirm the outcome, so the form MAY already have been submitted. "
        "Check the employer's site first: if it went through, mark it applied in "
        "HireSense; if not, apply manually or choose Don't apply. Retrying fills and "
        "submits the form again.",
        "",
    ]


def _paused_intro(count: int) -> list[str]:
    noun = "application" if count == 1 else "applications"
    return [
        f"Auto-apply paused {count} {noun} before submitting: it could not answer a "
        "question from your profile, your verified claims, or the job posting, or it "
        "could not safely continue on the employer's form. Nothing goes out until "
        "you look. The reason is listed for each.",
        "",
    ]


def _list(lines: list[str], attempts: list[Any], budget: int) -> int:
    """Append one line per attempt within `budget`; return what is left of it."""
    shown = attempts[: max(budget, 0)]
    for attempt in shown:
        job = getattr(attempt, "job_id", "") or "unknown job"
        reason = getattr(attempt, "escalation_reason", None) or "needs review"
        lines.append(f"- {job}: {reason}")
    remaining = len(attempts) - len(shown)
    if remaining > 0:
        lines.append(f"- ...and {remaining} more")
    return budget - len(shown)
