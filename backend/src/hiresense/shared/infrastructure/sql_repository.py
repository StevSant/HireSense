from __future__ import annotations

from typing import Any, Callable, TypeVar

from sqlalchemy import Select, func, select

RowT = TypeVar("RowT")
DomainT = TypeVar("DomainT")


class SqlRepository:
    """Shared plumbing for the sync SQLAlchemy repositories.

    Owns the session factory and the recurring CRUD shapes: insert-and-map,
    get-by-pk, select one/many, update-by-pk, delete-by-pk. Each helper takes
    the ORM->domain mapper explicitly so repositories that span several ORM
    classes reuse the same plumbing. Bespoke queries keep using
    ``self._session_factory`` directly.
    """

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def _insert(self, row: RowT, map_row: Callable[[RowT], DomainT]) -> DomainT:
        with self._session_factory() as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return map_row(row)

    def _get_by_pk(
        self, orm_cls: type[RowT], pk: Any, map_row: Callable[[RowT], DomainT]
    ) -> DomainT | None:
        with self._session_factory() as session:
            row = session.get(orm_cls, pk)
            return map_row(row) if row is not None else None

    def _select_one(self, stmt: Select[Any], map_row: Callable[[Any], DomainT]) -> DomainT | None:
        with self._session_factory() as session:
            row = session.scalars(stmt).first()
            return map_row(row) if row is not None else None

    def _select_all(self, stmt: Select[Any], map_row: Callable[[Any], DomainT]) -> list[DomainT]:
        with self._session_factory() as session:
            return [map_row(r) for r in session.scalars(stmt).all()]

    def _count(self, stmt: Select[Any]) -> int:
        """Count the rows ``stmt`` would return, ignoring its ORDER BY/LIMIT.

        Pass the same filtered statement a list method pages over, so the total
        a paginated endpoint reports always matches the rows it can serve.

        Assumes ``stmt`` yields one row per listed item, which holds for the
        single-entity selects every caller passes (``select(SomeOrm)`` plus
        filters). A join to a one-to-many table yields one row per match, so
        the total counts matches, not distinct parents; add ``.distinct()``
        to the list statement too if it should count parents. Joins whose
        tables share column names (``id``, ``created_at``) are safe: the
        subquery de-duplicates them as ``id``/``id_1``.
        """
        counted = select(func.count()).select_from(
            stmt.order_by(None).limit(None).offset(None).subquery()
        )
        with self._session_factory() as session:
            return int(session.scalar(counted) or 0)

    def _update_by_pk(
        self,
        orm_cls: type[RowT],
        pk: Any,
        fields: dict[str, Any],
        map_row: Callable[[RowT], DomainT],
    ) -> DomainT | None:
        with self._session_factory() as session:
            row = session.get(orm_cls, pk)
            if row is None:
                return None
            for key, value in fields.items():
                setattr(row, key, value)
            session.commit()
            session.refresh(row)
            return map_row(row)

    def _delete_by_pk(self, orm_cls: type[Any], pk: Any) -> bool:
        with self._session_factory() as session:
            row = session.get(orm_cls, pk)
            if row is None:
                return False
            session.delete(row)
            session.commit()
            return True
