"""Tests for CBZ comic scanner and embedded ComicInfo.xml adoption (written first)."""

import zipfile
from pathlib import Path

from sqlalchemy import select

from metashelf.db.models import Artwork, Item, Library
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.domain.models import ComicMetadata
from metashelf.scanner.comic import scan_comic_library

EMBEDDED_COMICINFO = """<?xml version="1.0" encoding="utf-8"?>
<ComicInfo>
  <Title>Court of Owls</Title>
  <Series>Batman</Series>
  <Number>1</Number>
  <Volume>2</Volume>
  <Year>2011</Year>
  <Publisher>DC Comics</Publisher>
  <Writer>Scott Snyder</Writer>
  <Penciller>Greg Capullo</Penciller>
  <Summary>Bruce Wayne faces the Court of Owls.</Summary>
</ComicInfo>
"""

SIDECAR_COMICINFO = """<?xml version="1.0" encoding="utf-8"?>
<ComicInfo>
  <Title>Sidecar Wins Title</Title>
  <Series>Batman</Series>
  <Number>1</Number>
  <Year>2011</Year>
  <Publisher>DC Comics</Publisher>
</ComicInfo>
"""


def _make_cbz(path: Path, embedded_xml: str | None = None) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("001.jpg", b"fake-page-1")
        if embedded_xml:
            zf.writestr("ComicInfo.xml", embedded_xml)


async def test_scan_comic_library_embedded_and_sidecar_priority(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    run_migrations(db_url)
    engine = create_async_engine_with_wal(db_url)
    session_factory = create_session_factory(engine)

    comic_root = tmp_path / "comics"
    series_dir = comic_root / "Batman"
    series_dir.mkdir(parents=True)

    cbz1 = series_dir / "Batman #001 (2011).cbz"
    _make_cbz(cbz1, embedded_xml=EMBEDDED_COMICINFO)

    cbz2 = series_dir / "Batman #002 (2011).cbz"
    _make_cbz(cbz2, embedded_xml=EMBEDDED_COMICINFO)
    (series_dir / "Batman #002 (2011).xml").write_text(SIDECAR_COMICINFO, encoding="utf-8")

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(comic_root))
            session.add(lib)
            await session.commit()

            stats = await scan_comic_library(session, lib)
            assert stats.added == 2

            items = (await session.execute(select(Item).order_by(Item.rel_path))).scalars().all()
            assert len(items) == 2

            m1 = ComicMetadata.model_validate_json(items[0].metadata_json)
            assert m1.title == "Court of Owls"
            assert m1.writers == ["Scott Snyder"]
            assert m1.artists == ["Greg Capullo"]

            # Sidecar .xml wins over embedded ComicInfo.xml
            m2 = ComicMetadata.model_validate_json(items[1].metadata_json)
            assert m2.title == "Sidecar Wins Title"

            # Incremental skip
            stats2 = await scan_comic_library(session, lib)
            assert stats2.added == 0
            assert stats2.skipped == 2
    finally:
        await engine.dispose()


async def test_scan_comic_populates_pages_from_archive(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image

    from metashelf.domain.models import ComicPageType

    def png_bytes(w: int, h: int) -> bytes:
        buf = BytesIO()
        Image.new("RGB", (w, h), (1, 2, 3)).save(buf, format="PNG")
        return buf.getvalue()

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test2.db'}"
    run_migrations(db_url)
    engine = create_async_engine_with_wal(db_url)
    session_factory = create_session_factory(engine)

    comic_root = tmp_path / "comics2"
    series_dir = comic_root / "Saga"
    series_dir.mkdir(parents=True)

    # No PageCount/Pages in embedded ComicInfo -> filled from archive listing.
    cbz1 = series_dir / "Saga #001 (2012).cbz"
    with zipfile.ZipFile(cbz1, "w") as zf:
        zf.writestr("ComicInfo.xml", EMBEDDED_COMICINFO)
        zf.writestr("pages/002.png", png_bytes(20, 30))
        zf.writestr("pages/001.png", png_bytes(10, 15))
        zf.writestr("pages/010.png", png_bytes(5, 5))
        zf.writestr("Thumbs.db", b"junk")

    # Sidecar declares its own PageCount/Pages -> preserved, not overwritten.
    cbz2 = series_dir / "Saga #002 (2012).cbz"
    with zipfile.ZipFile(cbz2, "w") as zf:
        zf.writestr("001.png", png_bytes(7, 7))
    (series_dir / "Saga #002 (2012).xml").write_text(
        "<ComicInfo><Series>Saga</Series><Number>2</Number><PageCount>99</PageCount>"
        '<Pages><Page Image="0" Type="FrontCover"/></Pages></ComicInfo>',
        encoding="utf-8",
    )

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(comic_root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)

            items = list(
                (
                    await session.execute(
                        select(Item).where(Item.kind == "comic").order_by(Item.rel_path)
                    )
                )
                .scalars()
                .all()
            )
            assert len(items) == 2

            meta1 = ComicMetadata.model_validate_json(items[0].metadata_json)
            assert meta1.page_count == 3
            assert len(meta1.pages) == 3
            # Natural sort: 001 (10x15, FrontCover), 002 (20x30), 010 (5x5).
            assert meta1.pages[0].types == [ComicPageType.FRONT_COVER]
            assert (meta1.pages[0].image_width, meta1.pages[0].image_height) == (10, 15)
            assert (meta1.pages[1].image_width, meta1.pages[1].image_height) == (20, 30)
            assert meta1.pages[0].image_size > 0

            meta2 = ComicMetadata.model_validate_json(items[1].metadata_json)
            assert meta2.page_count == 99
            assert len(meta2.pages) == 1
            assert meta2.pages[0].types == [ComicPageType.FRONT_COVER]
    finally:
        await engine.dispose()


async def test_scan_comic_extracts_first_page_cover_when_missing(tmp_path: Path) -> None:
    from io import BytesIO

    from PIL import Image

    def png_bytes(w: int, h: int) -> bytes:
        buf = BytesIO()
        Image.new("RGB", (w, h), (10, 20, 30)).save(buf, format="PNG")
        return buf.getvalue()

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test3.db'}"
    run_migrations(db_url)
    engine = create_async_engine_with_wal(db_url)
    session_factory = create_session_factory(engine)

    comic_root = tmp_path / "comics3"
    series_dir = comic_root / "Saga"
    series_dir.mkdir(parents=True)
    cbz_path = series_dir / "Saga #001 (2012).cbz"
    with zipfile.ZipFile(cbz_path, "w") as zf:
        zf.writestr("001.png", png_bytes(12, 18))
        zf.writestr("002.png", png_bytes(20, 30))

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(comic_root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)

            item = (await session.execute(select(Item))).scalar_one()
            art = (await session.execute(select(Artwork))).scalar_one()
            cover_path = cbz_path.with_suffix(".jpg")
            assert cover_path.is_file()
            assert art.item_id == item.id
            assert art.type == "cover"
            assert art.rel_path == "Saga/Saga #001 (2012).jpg"
            assert (art.width, art.height) == (12, 18)
    finally:
        await engine.dispose()
