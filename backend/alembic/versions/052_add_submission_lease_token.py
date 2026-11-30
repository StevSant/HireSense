"""add a per-lease fencing token to submission attempts

Revision ID: 052
Revises: 051
Create Date: 2026-11-30

Every runner call after `/submission/lease` must present the token of the
lease it acts under (#277), so a stalled runner whose lease was swept and
re-issued cannot heartbeat, observe, record submit intent or complete the
attempt again. Compared only on a row already selected by primary key, so no
index. Rows leased before this migration have no token: their (old) runners
are refused and the sweep reclaims the lease.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "052"
down_revision: Union[str, None] = "051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "submission_attempts",
        sa.Column("lease_token", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("submission_attempts", "lease_token")
