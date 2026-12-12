"""Tests for per-library preferences storage and Settings UI."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from metashelf.config import Settings
from metashelf.db.models import Item, Library
from metashelf.main import create_app
from metashelf.scanner.movie import scan_movie_library
from metashelf.services.library_prefs import (
    LibraryPreferences,
    get_library_prefs,
    set_library_prefs,
)


def _setup_and_login(_client: TestClient) -> str:
    return ""


async def test_library_prefs_service_and_routes(tmp_path: Path) -> None:
    media_root = tmp_path / "movies"
    media_root.mkdir()
    app_settings = Settings(config_dir=tmp_path / "config", media_roots=str(media_root))
    app = create_app(settings=app_settings)

    with TestClient(app) as client:
        csrf = _setup_and_login(client)
        headers = {"X-CSRF-Token": csrf}

        async with app.state.session_factory() as session:
            lib = Library(name="Movies", type="movie", root_path=str(media_root))
            session.add(lib)
            await session.commit()
            lib_id = lib.id

            # Defaults
            defaults = await get_library_prefs(session, lib_id)
            assert defaults.naming_scheme == "file"
            assert defaults.language == "en-US"

            # Direct update
            await set_library_prefs(
                session,
                lib_id,
                LibraryPreferences(naming_scheme="folder", language="ja-JP"),
            )
            loaded = await get_library_prefs(session, lib_id)
            assert loaded.naming_scheme == "folder"
            assert loaded.language == "ja-JP"

        # GET form
        r_get = client.get(f"/settings/libraries/{lib_id}/prefs")
        assert r_get.status_code == 200
        assert "ja-JP" in r_get.text

        # POST update via route
        r_post = client.post(
            f"/settings/libraries/{lib_id}/prefs",
            headers=headers,
            data={
                "naming_scheme": "file",
                "language": "de-DE",
            },
        )
        assert r_post.status_code == 200
        assert "Saved" in r_post.text
        assert "de-DE" in r_post.text

        async with app.state.session_factory() as session:
            after = await get_library_prefs(session, lib_id)
            assert after.naming_scheme == "file"
            assert after.language == "de-DE"


async def test_library_naming_scheme_drives_movie_save(tmp_path: Path) -> None:
    media_root = tmp_path / "movies"
    movie_dir = media_root / "Inception (2010)"
    movie_dir.mkdir(parents=True)
    (movie_dir / "Inception (2010).mkv").write_bytes(b"video")
    app = create_app(settings=Settings(config_dir=tmp_path / "config", media_roots=str(media_root)))

    with TestClient(app) as client:
        async with app.state.session_factory() as session:
            lib = Library(name="Movies", type="movie", root_path=str(media_root))
            session.add(lib)
            await session.commit()
            await scan_movie_library(session, lib)
            item = await session.scalar(select(Item))
            assert item is not None
            item_id = item.id
            await set_library_prefs(
                session, lib.id, LibraryPreferences(naming_scheme="folder")
            )

        response = client.post(f"/movies/{item_id}/save")

        assert response.status_code == 200
        assert (movie_dir / "movie.nfo").is_file()
        assert not (movie_dir / "Inception (2010).nfo").exists()
