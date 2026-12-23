from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

from pydantic import BaseModel

from hiresense.agenda.domain.agenda_item_kind import AgendaItemKind


class AgendaSnooze(BaseModel):
    """Hides one kind of item for one application until a given moment."""

    application_id: uuid_mod.UUID
    kind: AgendaItemKind
    until: datetime
