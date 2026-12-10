"""Tests for the fanart.tv artwork provider and its TV artwork wiring."""

from io import BytesIO
from pathlib import Path

import httpx
import pytest
import respx
from PIL import Image
from sqlalchemy import select

from metashelf.db.models import Artwork, Item, Library
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.domain.models import ShowMetadata
from metashelf.providers.base import MissingApiKeyError, ProviderError, SearchQuery
from metashelf.providers.fanart import FanartTVProvider
from metashelf.services.tv_save import fill_missing_show_artwork_from_fanart

FANART_FIX = Path(__file__).parent / "fixtures" / "fanart"
def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (2, 2), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = _png_bytes()


async def test_fanart_missing_key() -> None:
    async with httpx.AsyncClient() as client:
        fanart = FanartTVProvider(api_key="", http_client=client)
        with pytest.raises(MissingApiKeyError):
            await fanart.artwork("show", "81189")


async def test_fanart_search_and_fetch_raise() -> None:
    async with httpx.AsyncClient() as client:
        fanart = FanartTVProvider(api_key="fanart-key", http_client=client)
        with pytest.raises(ProviderError):
            await fanart.search("show", SearchQuery(title="Breaking Bad"))
        with pytest.raises(ProviderError):
            await fanart.fetch("show", "81189")


@respx.mock
async def test_fanart_tv_artwork() -> None:
    respx.get("https://webservice.fanart.tv/v3/tv/81189").mock(
        return_value=httpx.Response(
            200, text=(FANART_FIX / "tv_81189.json").read_text(encoding="utf-8")
        )
    )
    async with httpx.AsyncClient() as client:
        fanart = FanartTVProvider(api_key="fanart-key", http_client=client)
        arts = await fanart.artwork("show", "81189")
        assert {a.type for a in arts} == {"poster", "fanart", "banner", "logo"}


@respx.mock
async def test_fill_missing_show_artwork_from_fanart(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    run_migrations(db_url)
    engine = create_async_engine_with_wal(db_url)
    session_factory = create_session_factory(engine)

    tv_root = tmp_path / "tv"
    show_dir = tv_root / "Breaking Bad (2008)"
    show_dir.mkdir(parents=True)
    (show_dir / "poster.jpg").write_bytes(b"existing-poster")

    respx.get("https://webservice.fanart.tv/v3/tv/81189").mock(
        return_value=httpx.Response(
            200, text=(FANART_FIX / "tv_81189.json").read_text(encoding="utf-8")
        )
    )
    respx.get(url__regex=r"https://assets\.fanart\.tv/.*").mock(
        return_value=httpx.Response(200, content=PNG_BYTES, headers={"content-type": "image/png"})
    )

    try:
        async with session_factory() as session:
            lib = Library(name="TV Shows", type="tv", root_path=str(tv_root))
            session.add(lib)
            await session.commit()
            show = Item(
                library_id=lib.id,
                kind="show",
                rel_path="Breaking Bad (2008)",
                title="Breaking Bad",
                provider_ids_json='{"tmdb": "1396", "tvdb": "81189"}',
                metadata_json=ShowMetadata(
                    title="Breaking Bad", tvdb_id="81189"
                ).model_dump_json(),
            )
            session.add(show)
            await session.commit()

            async with httpx.AsyncClient() as client:
                # No key configured -> no-op.
                assert (
                    await fill_missing_show_artwork_from_fanart(session, show, lib, client, "")
                    == 0
                )
                downloaded = await fill_missing_show_artwork_from_fanart(
                    session, show, lib, client, "fanart-key"
                )
            await session.commit()

            # Poster already existed; fanart/banner/logo were filled.
            assert downloaded == 3
            assert (show_dir / "poster.jpg").read_bytes() == b"existing-poster"
            assert (show_dir / "fanart.jpg").is_file()
            assert (show_dir / "banner.jpg").is_file()
            assert (show_dir / "logo.jpg").is_file()

            arts = (
                await session.execute(select(Artwork).where(Artwork.item_id == show.id))
            ).scalars().all()
            assert {a.type for a in arts} == {"fanart", "banner", "logo"}
    finally:
        await engine.dispose()
