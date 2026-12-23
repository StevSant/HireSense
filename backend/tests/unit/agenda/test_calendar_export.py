from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from hiresense.agenda.domain import InterviewKind, InterviewRound, render_calendar

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def _render(**fields) -> str:
    local = timezone(timedelta(hours=-5))
    interview = InterviewRound(
        id=uuid.UUID(int=1),
        application_id=uuid.UUID(int=2),
        kind=InterviewKind.SYSTEM_DESIGN,
        scheduled_at=datetime(2027, 1, 4, 9, 30, tzinfo=local),
        duration_minutes=45,
        **fields,
    )
    return render_calendar([(interview, "Engineer, Senior", "Acme; Co")], generated_at=NOW)


def test_event_times_are_utc_and_text_is_escaped():
    text = _render(location="https://meet.example/x", notes="Bring:\n- CV")
    assert "DTSTART:20270104T143000Z\r\n" in text
    assert "DTEND:20270104T151500Z\r\n" in text
    assert "SUMMARY:System design interview: Acme\\; Co (Engineer\\, Senior)\r\n" in text
    assert "DESCRIPTION:Bring:\\n- CV\r\n" in text
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")


def test_carriage_returns_cannot_inject_properties():
    assert "\r\nATTACH:" not in _render(notes="x\r\nATTACH:evil\rATTACH:evil")


def test_long_lines_fold_at_75_octets_and_unfold_losslessly():
    notes = "ñandú 🚀 " * 40
    text = _render(notes=notes)
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert notes in text.replace("\r\n ", "")
