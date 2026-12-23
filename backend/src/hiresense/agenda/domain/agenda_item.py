from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

from pydantic import BaseModel

from hiresense.agenda.domain.agenda_item_kind import AgendaItemKind
from hiresense.agenda.domain.agenda_priority import AgendaPriority


class AgendaItem(BaseModel):
    """One concrete thing to do about one application (computed, not persisted)."""

    kind: AgendaItemKind
    priority: AgendaPriority
    application_id: uuid_mod.UUID
    title: str
    company: str
    reason: str
    # When the item became (or becomes) relevant: the interview start, or the
    # moment the waiting began. Orders items within a priority.
    since: datetime
    url: str | None = None
    interview_id: uuid_mod.UUID | None = None
