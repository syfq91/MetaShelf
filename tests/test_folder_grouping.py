"""Tests for folder-structure grouping helper and its use in list views."""

from pathlib import Path

from fastapi.testclient import TestClient

from metashelf.config import Settings
from metashelf.db.models import Library
from metashelf.main import create_app
from metashelf.scanner.comic import scan_comic_library
from metashelf.scanner.ebook import scan_ebook_library
from metashelf.scanner.movie import scan_movie_library
from metashelf.services.grouping import UNFILED, folder_group_name, group_items_by_folder


class _FakeItem:
    def __init__(self, rel_path: str) -> None:
        self.rel_path = rel_path


def test_folder_group_name_uses_top_level_folder() -> None:
    assert folder_group_name("Inception (2010)/Inception.mkv") == "Inception (2010)"
    assert folder_group_name("Author/Series/Book 1.epub") == "Author"
    assert folder_group_name("Batman/Annual/Annual #1.cbz") == "Batman"
    assert folder_group_name("Loose Book.epub") == UNFILED


def test_group_items_by_folder_preserves_order_and_sorts_groups() -> None:
    items = [
        _FakeItem("Zeta/one.mkv"),
        _FakeItem("Alpha/two.mkv"),
        _FakeItem("Zeta/three.mkv"),
        _FakeItem("loose.mkv"),
    ]
    groups = group_items_by_folder(items)  # type: ignore[arg-type]
    names = [name for name, _ in groups]
    assert names == ["Alpha", UNFILED, "Zeta"]
    zeta = dict(groups)["Zeta"]
    assert [i.rel_path for i in zeta] == ["Zeta/one.mkv", "Zeta/three.mkv"]


def _make_epub(path: Path) -> None:
    import zipfile

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")


def _make_cbz(path: Path) -> None:
    import zipfile

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("001.png", b"png")


def test_movie_view_groups_by_folder(tmp_path: Path) -> None:
    media_root = tmp_path / "movies"
    for folder, title in [("Inception (2010)", "Inception"), ("Heat (1995)", "Heat")]:
        d = media_root / folder
        d.mkdir(parents=True)
        (d / f"{title}.mkv").write_bytes(b"video")

    app = create_app(settings=Settings(config_dir=tmp_path / "config", media_roots=str(media_root)))
    with TestClient(app) as client:
        import asyncio

        async def _scan() -> None:
            async with app.state.session_factory() as session:
                lib = Library(name="Movies", type="movie", root_path=str(media_root))
                session.add(lib)
                await session.commit()
                await scan_movie_library(session, lib)

        asyncio.run(_scan())

        r = client.get("/movies")
        assert r.status_code == 200
        assert "Inception (2010)" in r.text
        assert "Heat (1995)" in r.text


def test_ebook_and_comic_views_group_by_folder(tmp_path: Path) -> None:
    ebook_root = tmp_path / "ebooks"
    book_dir = ebook_root / "Herbert"
    book_dir.mkdir(parents=True)
    _make_epub(book_dir / "Dune.epub")

    comic_root = tmp_path / "comics"
    comic_dir = comic_root / "Batman"
    comic_dir.mkdir(parents=True)
    _make_cbz(comic_dir / "Batman #001.cbz")

    app = create_app(
        settings=Settings(
            config_dir=tmp_path / "config",
            media_roots=str(tmp_path),
        )
    )
    with TestClient(app) as client:
        import asyncio

        async def _scan() -> None:
            async with app.state.session_factory() as session:
                ebook_lib = Library(name="Books", type="ebook", root_path=str(ebook_root))
                comic_lib = Library(name="Comics", type="comic", root_path=str(comic_root))
                session.add_all([ebook_lib, comic_lib])
                await session.commit()
                await scan_ebook_library(session, ebook_lib)
                await scan_comic_library(session, comic_lib)

        asyncio.run(_scan())

        r_ebooks = client.get("/ebooks")
        assert r_ebooks.status_code == 200
        assert "Herbert" in r_ebooks.text

        r_comics = client.get("/comics")
        assert r_comics.status_code == 200
        assert "Batman" in r_comics.text
