"""Tests for comic sidecar cover discovery (including -poster variants)."""

import asyncio
import zipfile
from io import BytesIO
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from metashelf.db.models import Artwork, Item, Library
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.domain.models import ArtworkType, LibraryType
from metashelf.scanner.comic import scan_comic_library


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (40, 60), color=color).save(buf, format="PNG")
    return buf.getvalue()


def _make_cbz(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("001.png", _png_bytes((20, 40, 80)))


def test_scan_comic_links_poster_sidecar_without_extracting(tmp_path: Path) -> None:
    comics_dir = tmp_path / "comics"
    series_dir = comics_dir / "Railgun"
    series_dir.mkdir(parents=True)

    cbz_poster = series_dir / "Railgun v01.cbz"
    _make_cbz(cbz_poster)
    poster_path = series_dir / "Railgun v01-poster.jpg"
    poster_path.write_bytes(_png_bytes((200, 30, 30)))

    cbz_plain = series_dir / "Railgun v02.cbz"
    _make_cbz(cbz_plain)
    plain_path = series_dir / "Railgun v02.jpg"
    plain_path.write_bytes(_png_bytes((30, 200, 30)))
    (series_dir / "Railgun v02-poster.jpg").write_bytes(_png_bytes((200, 200, 30)))

    cbz_extract = series_dir / "Railgun v03.cbz"
    _make_cbz(cbz_extract)

    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    run_migrations(db_url)

    async def _run() -> dict[str, str]:
        engine = create_async_engine_with_wal(db_url)
        session_factory = create_session_factory(engine)
        try:
            async with session_factory() as session:
                lib = Library(
                    name="Comics",
                    type=LibraryType.COMIC.value,
                    root_path=str(comics_dir),
                    enabled=True,
                )
                session.add(lib)
                await session.flush()
                await scan_comic_library(session, lib)

                rows = (
                    await session.execute(
                        select(Item.rel_path, Artwork.rel_path)
                        .join(Artwork, Artwork.item_id == Item.id)
                        .where(Artwork.type == ArtworkType.COVER.value)
                    )
                ).all()
                return {item_rel: art_rel for item_rel, art_rel in rows}
        finally:
            await engine.dispose()

    covers = asyncio.run(_run())
    # Uses -poster.jpg when <name>.jpg does not exist, without extracting <name>.jpg
    assert covers["Railgun/Railgun v01.cbz"] == "Railgun/Railgun v01-poster.jpg"
    assert not (series_dir / "Railgun v01.jpg").exists()
    # Prefers <name>.jpg over <name>-poster.jpg when both exist
    assert covers["Railgun/Railgun v02.cbz"] == "Railgun/Railgun v02.jpg"
    # Falls back to extracting page 1 when neither sidecar exists
    assert covers["Railgun/Railgun v03.cbz"] == "Railgun/Railgun v03.jpg"
    assert (series_dir / "Railgun v03.jpg").is_file()
