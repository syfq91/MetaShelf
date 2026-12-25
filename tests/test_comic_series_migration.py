"""Tests for migration 0005_strip_unmatched_comic_series_tags."""

import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_migration_0005_strips_trailing_tags_from_unmatched_comics(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    db_url = f"sqlite:///{db_path}"
    alembic_ini = Path(__file__).resolve().parent.parent / "alembic.ini"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "0004_drop_sidecar_provenance")

    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO library (name, type, root_path, enabled) "
                "VALUES ('Comics', 'comic', '/tmp/comics', 1)"
            )
        )
        lib_id = conn.execute(text("SELECT id FROM library")).scalar_one()
        rows = [
            (
                lib_id,
                "comic",
                "a.cbz",
                "unmatched",
                json.dumps({"series": "A Certain Scientific Railgun (Digital) (danke-Empire)"}),
            ),
            (
                lib_id,
                "comic",
                "b.cbz",
                "unmatched",
                json.dumps({"series": "My Dress-Up Darling [Semi-Colored] (Digital) (wangson)"}),
            ),
            (
                lib_id,
                "comic",
                "c.cbz",
                "unmatched",
                json.dumps({"series": "(Tag Only)"}),
            ),
            (
                lib_id,
                "comic",
                "d.cbz",
                "unmatched",
                json.dumps({"series": "Kakkou no Iinazuke"}),
            ),
            (
                lib_id,
                "comic",
                "e.cbz",
                "matched",
                json.dumps({"series": "Matched Series (Digital) (Group)"}),
            ),
            (
                lib_id,
                "comic",
                "f.cbz",
                "complete",
                json.dumps({"series": "Complete Series (Digital) (Group)"}),
            ),
        ]
        for lib_id_val, kind, rel_path, state, meta_json in rows:
            conn.execute(
                text(
                    "INSERT INTO item "
                    "(library_id, kind, rel_path, title, state, provider_ids_json, metadata_json) "
                    "VALUES (:lib_id, :kind, :rel_path, :title, :state, '{}', :meta_json)"
                ),
                {
                    "lib_id": lib_id_val,
                    "kind": kind,
                    "rel_path": rel_path,
                    "title": rel_path,
                    "state": state,
                    "meta_json": meta_json,
                },
            )

    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        result = {
            rel_path: json.loads(meta_json)["series"]
            for rel_path, meta_json in conn.execute(
                text("SELECT rel_path, metadata_json FROM item")
            ).all()
        }
    engine.dispose()

    assert result["a.cbz"] == "A Certain Scientific Railgun"
    assert result["b.cbz"] == "My Dress-Up Darling"
    assert result["c.cbz"] == "(Tag Only)"
    assert result["d.cbz"] == "Kakkou no Iinazuke"
    assert result["e.cbz"] == "Matched Series (Digital) (Group)"
    assert result["f.cbz"] == "Complete Series (Digital) (Group)"
