"""remove tracking parameters from We Work Remotely job ids

The adapter used to keep the feed's ``?utm_...`` suffix in ``source_id``, so the
next fetch, which uses the bare slug, would insert every stored job again.

Revision ID: 055
Revises: 054
Create Date: 2026-12-31
"""

import hashlib
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "055"
down_revision: Union[str, None] = "054"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_IDENTITY_KEY_LENGTH = 64

_jobs = sa.table(
    "ingested_jobs",
    sa.column("id", sa.String),
    sa.column("bucket", sa.String),
    sa.column("source", sa.String),
    sa.column("source_id", sa.String),
    sa.column("identity_key", sa.String),
)


def _identity_key(source_id: str) -> str:
    """Frozen copy of ``hiresense.ingestion.domain.identity_key``."""
    if len(source_id) <= _IDENTITY_KEY_LENGTH:
        return source_id
    return hashlib.sha256(source_id.encode("utf-8")).hexdigest()


def upgrade() -> None:
    connection = op.get_bind()
    rows = connection.execute(
        sa.select(_jobs.c.id, _jobs.c.bucket, _jobs.c.source_id, _jobs.c.identity_key)
        .where(_jobs.c.source == "weworkremotely")
        .order_by(_jobs.c.id)
    ).all()
    taken = {(row.bucket, row.identity_key) for row in rows}
    for row in rows:
        slug = (row.source_id or "").partition("?")[0]
        if not slug or slug == row.source_id:
            continue
        key = _identity_key(slug)
        # The job was already saved again under its clean id. Keep both rows:
        # deleting one could drop history or scores that point at it.
        if (row.bucket, key) in taken:
            continue
        taken.add((row.bucket, key))
        connection.execute(
            _jobs.update().where(_jobs.c.id == row.id).values(source_id=slug, identity_key=key)
        )


def downgrade() -> None:
    """Nothing to restore: the removed suffix carried no information about the job."""
