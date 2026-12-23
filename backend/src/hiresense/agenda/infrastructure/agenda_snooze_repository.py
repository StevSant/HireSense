from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from hiresense.agenda.domain import AgendaItemKind, AgendaSnooze
from hiresense.agenda.infrastructure.orm import AgendaSnoozeOrm
from hiresense.shared.infrastructure import SqlRepository
from hiresense.shared.kernel import as_utc


def _to_domain(row: AgendaSnoozeOrm) -> AgendaSnooze:
    return AgendaSnooze(
        application_id=row.application_id,
        kind=AgendaItemKind(row.kind),
        until=as_utc(row.until) or row.until,
    )


class AgendaSnoozeRepository(SqlRepository):
    def upsert(self, snooze: AgendaSnooze) -> None:
        with self._session_factory() as session:
            session.merge(
                AgendaSnoozeOrm(
                    application_id=snooze.application_id,
                    kind=snooze.kind.value,
                    until=snooze.until,
                )
            )
            session.commit()

    def list_active(self, now: datetime) -> list[AgendaSnooze]:
        return self._select_all(
            select(AgendaSnoozeOrm).where(AgendaSnoozeOrm.until > now), _to_domain
        )
