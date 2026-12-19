"""Tests for library index pagination (TV/music/ebooks/comics list fragments)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from metashelf.config import Settings
from metashelf.db.models import Item, Library
from metashelf.main import create_app


@pytest.mark.parametrize(
    "route,kind,prefix,pane",
    [
        ("/ebooks", "ebook", "Book", "ebook-list-pane"),
        ("/comics", "comic", "Comic", "comic-list-pane"),
        ("/tv", "show", "Show", "tv-tree-list"),
        ("/music", "artist", "Artist", "music-list-pane"),
    ],
)
async def test_index_pagination(
    route: str, kind: str, prefix: str, pane: str, tmp_path: Path
) -> None:
    app = create_app(settings=Settings(config_dir=tmp_path / "config"))
    with TestClient(app) as client:
        async with app.state.session_factory() as session:
            root = tmp_path / "media"
            root.mkdir()
            lib = Library(name="Lib", type="movie", root_path=str(root))
            session.add(lib)
            await session.flush()
            for i in range(1, 56):
                session.add(
                    Item(
                        library_id=lib.id,
                        kind=kind,
                        rel_path=f"{prefix} {i:03d}/file",
                        title=f"{prefix} {i:03d}",
                        metadata_json="{}",
                    )
                )
            await session.commit()

        r = client.get(route)
        assert r.status_code == 200
        assert f"{prefix} 001" in r.text
        assert f"{prefix} 050" in r.text
        assert f"{prefix} 051" not in r.text
        # Infinite-scroll sentinel pointing at the next page fragment. It must
        # observe the scroll pane (root:) because `revealed` never fires for
        # elements inside a nested overflow-y-auto container, and it also
        # responds to a click as a manual fallback.
        assert f"{route}/list?" in r.text
        assert f"intersect once root:#{pane}, click" in r.text
        assert 'hx-trigger="revealed"' not in r.text

        r2 = client.get(f"{route}/list?page=2")
        assert r2.status_code == 200
        assert f"{prefix} 051" in r2.text
        assert f"{prefix} 055" in r2.text
        assert "Loading more" not in r2.text
        if route == "/comics":
            assert "comic-folder-2-1" in r2.text
            assert "comic-folder-1-1" not in r2.text
