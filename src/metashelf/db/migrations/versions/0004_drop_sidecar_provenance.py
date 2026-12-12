"""Drop write-only ``sidecar_file`` provenance columns.

``source``, ``source_id`` and ``sha256`` were written with every downloaded
subtitle/lyrics file but never read.

Revision ID: 0004_drop_sidecar_provenance
Revises: 0003_scan_job_dedupe
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_drop_sidecar_provenance"
down_revision: str | Sequence[str] | None = "0003_scan_job_dedupe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("sidecar_file") as batch_op:
        batch_op.drop_column("source")
        batch_op.drop_column("source_id")
        batch_op.drop_column("sha256")


def downgrade() -> None:
    with op.batch_alter_table("sidecar_file") as batch_op:
        batch_op.add_column(sa.Column("source", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("source_id", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("sha256", sa.String(length=64), nullable=True))
