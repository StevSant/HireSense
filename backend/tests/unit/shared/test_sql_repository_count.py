"""SqlRepository._count over single-entity selects and joins (#272)."""

from __future__ import annotations

from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from hiresense.shared.infrastructure import SqlRepository


class _Base(DeclarativeBase):
    pass


class _Parent(_Base):
    __tablename__ = "count_parent"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)


class _Child(_Base):
    __tablename__ = "count_child"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)
    parent_id: Mapped[int] = mapped_column(ForeignKey("count_parent.id"))


def _repo() -> SqlRepository:
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    with factory() as session:
        session.add_all([_Parent(id=1, name="a"), _Parent(id=2, name="b"), _Parent(id=3, name="c")])
        session.add_all(
            [
                _Child(id=1, name="x", parent_id=1),
                _Child(id=2, name="y", parent_id=1),
                _Child(id=3, name="z", parent_id=2),
            ]
        )
        session.commit()
    return SqlRepository(factory)


def test_counts_a_single_entity_select_ignoring_order_and_window():
    stmt = select(_Parent).order_by(_Parent.name).limit(1).offset(1)

    assert _repo()._count(stmt) == 3


def test_counts_a_select_whose_joined_tables_share_column_names():
    # Both tables have `id` and `name`; the subquery must not clash on them.
    stmt = select(_Parent, _Child).join(_Child, _Child.parent_id == _Parent.id)

    assert _repo()._count(stmt) == 3


def test_one_to_many_join_counts_matches_unless_distinct():
    stmt = select(_Parent).join(_Child, _Child.parent_id == _Parent.id)

    assert _repo()._count(stmt) == 3
    assert _repo()._count(stmt.distinct()) == 2
