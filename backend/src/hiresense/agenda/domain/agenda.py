from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from hiresense.agenda.domain.agenda_item import AgendaItem
from hiresense.agenda.domain.pipeline_snapshot import PipelineSnapshot
from hiresense.agenda.domain.setup_step import SetupStep


class Agenda(BaseModel):
    generated_at: datetime
    items: list[AgendaItem]
    pipeline: PipelineSnapshot
    pending_inbox_signals: int
    setup: list[SetupStep]
