"""Tests for folder-level bulk editing on Comics and Ebooks."""

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from metashelf.config import Settings
from metashelf.db.models import Item, Library
from metashelf.domain.models import (
    ComicMetadata,
    EbookMetadata,
    ItemKind,
    ItemState,
    LibraryType,
)
from metashelf.main import create_app


def _seed_items(app, comics_dir: Path, ebooks_dir: Path) -> None:
    async def _run() -> None:
        async with app.state.session_factory() as session:
            comic_lib = Library(
                name="Comics",
                type=LibraryType.COMIC.value,
                root_path=str(comics_dir),
                enabled=True,
            )
            ebook_lib = Library(
                name="Ebooks",
                type=LibraryType.EBOOK.value,
                root_path=str(ebooks_dir),
                enabled=True,
            )
            session.add_all([comic_lib, ebook_lib])
            await session.flush()

            c1 = comics_dir / "Railgun" / "Railgun v01.cbz"
            c2 = comics_dir / "Railgun" / "Railgun v02.cbz"
            c1.parent.mkdir(parents=True, exist_ok=True)
            c1.write_bytes(b"cbz1")
            c2.write_bytes(b"cbz2")

            m1 = ComicMetadata(
                series="Railgun",
                title="Vol 1",
                number="1",
                volume=1,
                year=2011,
                publisher="Seven Seas",
                writers=["Kazuma Kamachi"],
            )
            m2 = ComicMetadata(
                series="Railgun",
                title="Vol 2",
                number="2",
                volume=2,
                year=2012,
                publisher="Yen Press",
                writers=["Kazuma Kamachi", "Motoi Fuyukawa"],
            )
            session.add_all(
                [
                    Item(
                        library_id=comic_lib.id,
                        kind=ItemKind.COMIC.value,
                        rel_path="Railgun/Railgun v01.cbz",
                        title="Vol 1",
                        year=2011,
                        state=ItemState.UNMATCHED.value,
                        metadata_json=m1.model_dump_json(),
                    ),
                    Item(
                        library_id=comic_lib.id,
                        kind=ItemKind.COMIC.value,
                        rel_path="Railgun/Railgun v02.cbz",
                        title="Vol 2",
                        year=2012,
                        state=ItemState.UNMATCHED.value,
                        metadata_json=m2.model_dump_json(),
                    ),
                ]
            )

            e1 = ebooks_dir / "Dune" / "Dune 1.epub"
            e2 = ebooks_dir / "Dune" / "Dune 2.epub"
            e1.parent.mkdir(parents=True, exist_ok=True)
            e1.write_bytes(b"epub1")
            e2.write_bytes(b"epub2")

            em1 = EbookMetadata(
                title="Dune",
                authors=["Frank Herbert"],
                series="Dune Saga",
                series_index="1",
                publisher="Chilton",
            )
            em2 = EbookMetadata(
                title="Dune Messiah",
                authors=["Frank Herbert"],
                series="Dune Saga",
                series_index="2",
                publisher="Putnam",
            )
            session.add_all(
                [
                    Item(
                        library_id=ebook_lib.id,
                        kind=ItemKind.EBOOK.value,
                        rel_path="Dune/Dune 1.epub",
                        title="Dune",
                        state=ItemState.UNMATCHED.value,
                        metadata_json=em1.model_dump_json(),
                    ),
                    Item(
                        library_id=ebook_lib.id,
                        kind=ItemKind.EBOOK.value,
                        rel_path="Dune/Dune 2.epub",
                        title="Dune Messiah",
                        state=ItemState.UNMATCHED.value,
                        metadata_json=em2.model_dump_json(),
                    ),
                ]
            )
            await session.commit()

    asyncio.run(_run())


def test_comic_folder_bulk_edit_and_save(tmp_path: Path) -> None:
    comics_dir = tmp_path / "comics"
    ebooks_dir = tmp_path / "ebooks"
    app = create_app(settings=Settings(config_dir=tmp_path / "config"))
    with TestClient(app) as client:
        _seed_items(app, comics_dir, ebooks_dir)
        # Folder header links to bulk edit while chevron keeps toggle
        r_index = client.get("/comics")
        assert r_index.status_code == 200
        assert "/comics/bulk?folder=Railgun" in r_index.text
        assert "toggleTreeContainer" in r_index.text

        # Missing folder returns 404
        assert client.get("/comics/bulk?folder=DoesNotExist").status_code == 404

        # Open bulk edit modal/pane for Railgun
        r_bulk = client.get("/comics/bulk?folder=Railgun")
        assert r_bulk.status_code == 200
        # Uniform field shows value directly
        assert 'value="Railgun"' in r_bulk.text
        # Differing fields show *varies* dropdown with both options
        assert "*varies*" in r_bulk.text
        assert "Seven Seas" in r_bulk.text
        assert "Yen Press" in r_bulk.text
        assert "Custom value..." in r_bulk.text

        # Apply: pick Seven Seas, custom story_arc, leave year/title *varies*
        r_edit = client.post(
            "/comics/bulk/edit",
            data={
                "folder": "Railgun",
                "series": "A Certain Scientific Railgun",
                "title": "__VARIES__",
                "number": "__VARIES__",
                "volume": "__VARIES__",
                "year": "__VARIES__",
                "publisher": "Seven Seas",
                "writers": "__VARIES__",
                "manga": "YesAndRightToLeft",
                "story_arc": "__CUSTOM__",
                "story_arc__custom": "Level Upper",
            },
        )
        assert r_edit.status_code == 200
        assert "Staged changes on 2 of 2 comics (dirty)." in r_edit.text
        trigger = json.loads(r_edit.headers["HX-Trigger"])
        assert len(trigger["metashelf:items-updated"]["items"]) == 2
        assert all(u["state"] == "dirty" for u in trigger["metashelf:items-updated"]["items"])
        assert 'value="A Certain Scientific Railgun"' in r_edit.text
        assert 'value="Seven Seas"' in r_edit.text
        assert 'value="Level Upper"' in r_edit.text

        async def _check_db() -> list[tuple[str, str, ComicMetadata]]:
            async with app.state.session_factory() as session:
                items = list(
                    (
                        await session.execute(
                            select(Item)
                            .where(Item.kind == ItemKind.COMIC.value)
                            .order_by(Item.rel_path.asc())
                        )
                    )
                    .scalars()
                    .all()
                )
                return [
                    (it.state, it.title, ComicMetadata.model_validate_json(it.metadata_json))
                    for it in items
                ]

        rows = asyncio.run(_check_db())
        assert [r[0] for r in rows] == [ItemState.DIRTY.value, ItemState.DIRTY.value]
        # Untouched *varies* fields stayed distinct per item
        assert rows[0][2].year == 2011
        assert rows[1][2].year == 2012
        assert rows[0][2].title == "Vol 1"
        assert rows[1][2].title == "Vol 2"
        # Updated fields applied to all items
        assert all(r[2].series == "A Certain Scientific Railgun" for r in rows)
        assert all(r[2].publisher == "Seven Seas" for r in rows)
        assert all(r[2].story_arc == "Level Upper" for r in rows)
        assert all(r[2].manga.value == "YesAndRightToLeft" for r in rows)

        # Save all sidecars to disk
        r_save = client.post("/comics/bulk/save", data={"folder": "Railgun"})
        assert r_save.status_code == 200
        assert "Saved 2 ComicInfo XML sidecars to disk." in r_save.text
        save_items = json.loads(r_save.headers["HX-Trigger"])["metashelf:items-updated"]["items"]
        assert all(u["state"] == "matched" for u in save_items)
        assert (comics_dir / "Railgun" / "Railgun v01.xml").is_file()
        assert (comics_dir / "Railgun" / "Railgun v02.xml").is_file()
        xml1 = (comics_dir / "Railgun" / "Railgun v01.xml").read_text(encoding="utf-8")
        assert "<Publisher>Seven Seas</Publisher>" in xml1
        assert "<StoryArc>Level Upper</StoryArc>" in xml1
        assert "<Manga>YesAndRightToLeft</Manga>" in xml1


def test_ebook_folder_bulk_edit_and_save(tmp_path: Path) -> None:
    comics_dir = tmp_path / "comics"
    ebooks_dir = tmp_path / "ebooks"
    app = create_app(settings=Settings(config_dir=tmp_path / "config"))
    with TestClient(app) as client:
        _seed_items(app, comics_dir, ebooks_dir)
        r_index = client.get("/ebooks")
        assert r_index.status_code == 200
        assert "/ebooks/bulk?folder=Dune" in r_index.text

        r_bulk = client.get("/ebooks/bulk?folder=Dune")
        assert r_bulk.status_code == 200
        assert 'value="Dune Saga"' in r_bulk.text
        assert 'value="Frank Herbert"' in r_bulk.text
        assert "*varies*" in r_bulk.text
        assert "Chilton" in r_bulk.text
        assert "Putnam" in r_bulk.text

        r_edit = client.post(
            "/ebooks/bulk/edit",
            data={
                "folder": "Dune",
                "title": "__VARIES__",
                "authors": "Frank Herbert",
                "series": "Dune Chronicles",
                "series_index": "__VARIES__",
                "publisher": "Chilton",
                "subjects": "__CUSTOM__",
                "subjects__custom": "Sci-Fi, Classic",
            },
        )
        assert r_edit.status_code == 200
        assert "Staged changes on 2 of 2 ebooks (dirty)." in r_edit.text
        e_trigger = json.loads(r_edit.headers["HX-Trigger"])
        assert len(e_trigger["metashelf:items-updated"]["items"]) == 2
        assert all(u["state"] == "dirty" for u in e_trigger["metashelf:items-updated"]["items"])

        r_save = client.post("/ebooks/bulk/save", data={"folder": "Dune"})
        assert r_save.status_code == 200
        assert "Saved 2 .opf sidecars to disk." in r_save.text
        opf1 = (ebooks_dir / "Dune" / "Dune 1.opf").read_text(encoding="utf-8")
        opf2 = (ebooks_dir / "Dune" / "Dune 2.opf").read_text(encoding="utf-8")
        assert "Chilton" in opf1 and "Chilton" in opf2
        assert "Dune Messiah" in opf2
        assert "Sci-Fi" in opf1 and "Classic" in opf2
