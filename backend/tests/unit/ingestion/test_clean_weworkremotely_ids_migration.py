from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from hiresense.ingestion.domain import identity_key
from hiresense.ingestion.domain.models import NormalizedJob
from hiresense.ingestion.infrastructure import JobsRepository
from hiresense.ingestion.infrastructure.models import IngestedJob
from hiresense.shared.infrastructure.database import Base

MIGRATION = (
    Path(__file__).parents[3] / "alembic" / "versions" / "055_clean_weworkremotely_source_ids.py"
)
LONG_SLUG = "acme-" + "x" * 80


def _migrate(engine) -> None:
    spec = importlib.util.spec_from_file_location("migration_055", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
        module.upgrade()


def _job(job_id: str, source_id: str, source: str = "weworkremotely") -> NormalizedJob:
    return NormalizedJob(
        id=job_id,
        source=source,
        source_type="rss",
        source_id=source_id,
        title="Engineer",
        company="Acme",
        description="Build APIs.",
        url=f"https://jobs.test/{source_id}",
    )


@pytest.fixture
def engine():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def _migrated_ids(engine, *jobs: NormalizedJob) -> dict[str, tuple[str, str]]:
    repo = JobsRepository(lambda: Session(engine), bucket="boards")
    repo.bulk_upsert(list(jobs))
    _migrate(engine)
    with Session(engine) as session:
        rows = session.scalars(select(IngestedJob)).all()
        return {row.id: (row.source_id, row.identity_key) for row in rows}


@pytest.mark.parametrize("slug", ["acme-1", LONG_SLUG])
def test_cleaned_job_matches_the_id_of_the_next_fetch(engine, slug: str) -> None:
    ids = _migrated_ids(engine, _job("a", f"{slug}?utm_source=rss&utm_campaign=back-end"))

    assert ids == {"a": (slug, identity_key(_job("new", slug)))}


def test_leaves_other_sources_alone(engine) -> None:
    other = _job("b", "x?id=1", source="himalayas")

    assert _migrated_ids(engine, other)["b"][0] == "x?id=1"


def test_keeps_both_rows_when_the_clean_id_is_taken(engine) -> None:
    ids = _migrated_ids(engine, _job("dirty", "acme-1?utm_source=rss"), _job("clean", "acme-1"))

    assert ids["clean"][0] == "acme-1"
    assert ids["dirty"][0] == "acme-1?utm_source=rss"
