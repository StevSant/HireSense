from __future__ import annotations

import enum
import uuid as uuid_mod
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from hiresense.agenda.domain import InterviewRound
from hiresense.agenda.infrastructure.orm import InterviewRoundOrm
from hiresense.shared.infrastructure import SqlRepository
from hiresense.shared.kernel import as_utc

_FIELDS = (
    "id",
    "application_id",
    "kind",
    "scheduled_at",
    "duration_minutes",
    "location",
    "interviewer",
    "notes",
    "outcome",
)


def _to_domain(row: InterviewRoundOrm) -> InterviewRound:
    values = {field: getattr(row, field) for field in _FIELDS}
    # SQLite drops the offset on read; the domain always works in aware UTC.
    values["scheduled_at"] = as_utc(row.scheduled_at)
    return InterviewRound.model_validate(values)


def _to_column(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    return value


class InterviewRoundRepository(SqlRepository):
    def add(self, interview: InterviewRound) -> InterviewRound:
        row = InterviewRoundOrm(
            **{field: _to_column(getattr(interview, field)) for field in _FIELDS}
        )
        return self._insert(row, _to_domain)

    def get(self, round_id: uuid_mod.UUID) -> InterviewRound | None:
        return self._get_by_pk(InterviewRoundOrm, round_id, _to_domain)

    def list_all(self) -> list[InterviewRound]:
        stmt = select(InterviewRoundOrm).order_by(
            InterviewRoundOrm.scheduled_at, InterviewRoundOrm.id
        )
        return self._select_all(stmt, _to_domain)

    def list_for(self, application_id: uuid_mod.UUID) -> list[InterviewRound]:
        stmt = (
            select(InterviewRoundOrm)
            .where(InterviewRoundOrm.application_id == application_id)
            .order_by(InterviewRoundOrm.scheduled_at, InterviewRoundOrm.id)
        )
        return self._select_all(stmt, _to_domain)

    def update(self, round_id: uuid_mod.UUID, changes: dict[str, Any]) -> InterviewRound | None:
        columns = {key: _to_column(value) for key, value in changes.items()}
        return self._update_by_pk(InterviewRoundOrm, round_id, columns, _to_domain)

    def delete(self, round_id: uuid_mod.UUID) -> bool:
        return self._delete_by_pk(InterviewRoundOrm, round_id)
