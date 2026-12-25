"""Strip trailing release tags from unmatched comic ``series`` values.

Items scanned before commit a25a3b6 retained trailing parenthetical or
bracketed tags (e.g. ``(Digital) (danke-Empire)``) in ``metadata_json.series``.
Because the scanner skips unchanged files, those stale values persisted in the
UI and Google Books search prefill.

Revision ID: 0005_strip_unmatched_comic_series_tags
Revises: 0004_drop_sidecar_provenance
Create Date: 2026-12-25
"""

import json
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_strip_unmatched_comic_series_tags"
down_revision: str | Sequence[str] | None = "0004_drop_sidecar_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRAILING_TAG_RE = re.compile(r"\s*(?:\([^)]*\)|\[[^\]]*\])\s*$")


def _strip_trailing_tags(value: str) -> str:
    cleaned = value
    while True:
        match = _TRAILING_TAG_RE.search(cleaned)
        if not match:
            break
        cleaned = cleaned[: match.start()].strip()
    return cleaned


def upgrade() -> None:
    conn = op.get_bind()
    item_table = sa.table(
        "item",
        sa.column("id", sa.Integer),
        sa.column("kind", sa.String),
        sa.column("state", sa.String),
        sa.column("metadata_json", sa.Text),
    )
    rows = conn.execute(
        sa.select(item_table.c.id, item_table.c.metadata_json).where(
            item_table.c.kind == "comic",
            item_table.c.state == "unmatched",
        )
    ).all()
    for item_id, raw_json in rows:
        if not raw_json:
            continue
        try:
            meta = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        if not isinstance(meta, dict):
            continue
        series = meta.get("series")
        if not isinstance(series, str) or not _TRAILING_TAG_RE.search(series):
            continue
        cleaned = _strip_trailing_tags(series)
        if not cleaned or cleaned == series:
            continue
        meta["series"] = cleaned
        conn.execute(
            item_table.update()
            .where(item_table.c.id == item_id)
            .values(metadata_json=json.dumps(meta))
        )


def downgrade() -> None:
    # One-way cleanup of stale release tags parsed before commit a25a3b6.
    pass
