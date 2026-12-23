from __future__ import annotations

from datetime import datetime
from typing import Protocol

from hiresense.agenda.domain.agenda_snooze import AgendaSnooze


class AgendaSnoozeRepositoryPort(Protocol):
    def upsert(self, snooze: AgendaSnooze) -> None: ...

    def list_active(self, now: datetime) -> list[AgendaSnooze]: ...
