"""Prevent duplicate active scan jobs for the same library.

The scheduler and filesystem watcher both check for an active scan job before
inserting, which is a check-then-insert race across processes. A partial unique
index makes the database the final arbiter.

Revision ID: 0003_scan_job_dedupe
Revises: 0002_drop_auth_and_scanned_at
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_scan_job_dedupe"
down_revision: str | Sequence[str] | None = "0002_drop_auth_and_scanned_at"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_ACTIVE_SCAN_PREDICATE = "type = 'scan_library' AND status IN ('pending', 'running')"


def upgrade() -> None:
    # Collapse pre-existing duplicates so the unique index can be created.
    op.execute(
        sa.text(
            f"""
            UPDATE job
               SET status = 'cancelled', finished_at = CURRENT_TIMESTAMP
             WHERE {_ACTIVE_SCAN_PREDICATE}
               AND id NOT IN (
                   SELECT MIN(id)
                     FROM job
                    WHERE {_ACTIVE_SCAN_PREDICATE}
                    GROUP BY json_extract(payload_json, '$.library_id')
               )
            """
        )
    )
    op.create_index(
        "uq_job_active_scan_library",
        "job",
        ["type", sa.text("json_extract(payload_json, '$.library_id')")],
        unique=True,
        sqlite_where=sa.text(_ACTIVE_SCAN_PREDICATE),
    )


def downgrade() -> None:
    op.drop_index("uq_job_active_scan_library", table_name="job")
