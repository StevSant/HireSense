from __future__ import annotations

from types import SimpleNamespace

import pytest

from hiresense.notifications.domain.agenda_email import render_agenda_email
from hiresense.notifications.domain.notification_service import NotificationService


def _agenda(count: int):
    item = SimpleNamespace(company="Acme", title="Dev", reason="Send a follow-up")
    return SimpleNamespace(
        items=[item] * count, pipeline=SimpleNamespace(applied_last_7_days=2, weekly_goal=5)
    )


def test_render():
    subject, body = render_agenda_email(_agenda(12))
    assert subject == "HireSense: 12 things to do for your job search"
    assert body.count("Send a follow-up") == 10
    assert "and 2 more" in body


@pytest.mark.asyncio
async def test_nothing_is_sent_when_there_is_nothing_to_do():
    sent = []
    service = NotificationService(
        sender=SimpleNamespace(send=sent.append), to_email="me@example.com"
    )
    assert await service.notify_agenda(_agenda(0)) is False
    assert await service.notify_agenda(_agenda(1)) is True
    assert len(sent) == 1
