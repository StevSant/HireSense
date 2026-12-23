from __future__ import annotations

from datetime import datetime, timezone

from hiresense.agenda.domain.interview_round import InterviewRound

# RFC 5545 limits a content line to 75 octets, continuation lines included.
_MAX_LINE_OCTETS = 75
_REMINDER_MINUTES = 60


def _escape(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Fold a content line at 75 octets without splitting a UTF-8 character."""
    chunks: list[str] = []
    current = ""
    size = 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > _MAX_LINE_OCTETS:
            chunks.append(current)
            current, size = "", 1  # the leading space of a continuation line
        current += char
        size += width
    chunks.append(current)
    return "\r\n ".join(chunks)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def render_calendar(
    rounds: list[tuple[InterviewRound, str, str]], *, generated_at: datetime
) -> str:
    """Render ``(round, job title, company)`` tuples as an iCalendar document."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HireSense//Interviews//EN"]
    for interview, title, company in rounds:
        label = interview.kind.value.replace("_", " ").capitalize()
        summary = f"{label} interview: {company} ({title})"
        details = [f"Interviewer: {interview.interviewer}"] if interview.interviewer else []
        if interview.notes:
            details.append(interview.notes)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{interview.id}@hiresense",
            f"DTSTAMP:{_stamp(generated_at)}",
            f"DTSTART:{_stamp(interview.scheduled_at)}",
            f"DTEND:{_stamp(interview.ends_at)}",
            f"SUMMARY:{_escape(summary)}",
        ]
        if interview.location:
            lines.append(f"LOCATION:{_escape(interview.location)}")
        if details:
            lines.append(f"DESCRIPTION:{_escape(chr(10).join(details))}")
        lines += [
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_escape(summary)}",
            f"TRIGGER:-PT{_REMINDER_MINUTES}M",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
