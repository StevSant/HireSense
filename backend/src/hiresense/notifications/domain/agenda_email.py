from __future__ import annotations

from typing import Any

_MAX_ITEMS = 10


def render_agenda_email(agenda: Any) -> tuple[str, str]:
    """Render today's agenda into (subject, plain-text body)."""
    count = len(agenda.items)
    noun = "thing" if count == 1 else "things"
    subject = f"HireSense: {count} {noun} to do for your job search"
    lines = ["Today, most pressing first:", ""]
    lines += [
        f"- {item.company} · {item.title}\n  {item.reason}" for item in agenda.items[:_MAX_ITEMS]
    ]
    if count > _MAX_ITEMS:
        lines.append(f"- …and {count - _MAX_ITEMS} more")
    lines += [
        "",
        f"Applications in the last 7 days: {agenda.pipeline.applied_last_7_days}"
        f" (goal {agenda.pipeline.weekly_goal})",
        "",
        "Open HireSense to act on these.",
    ]
    return subject, "\n".join(lines)
