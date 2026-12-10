"""Tests for cover-hash verification and candidate ranking in comic auto-matching."""

import json
import zipfile
from io import BytesIO
from pathlib import Path

import httpx
import respx
from PIL import Image
from sqlalchemy import select

from metashelf.db.models import Item, Library
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.matching.comic import auto_match_comic_library
from metashelf.matching.cover_hash import covers_look_same, hash_distance, image_average_hash
from metashelf.providers.comicvine import ComicVineProvider
from metashelf.providers.rate_limit import AsyncRateLimiter
from metashelf.scanner.comic import scan_comic_library


def _pattern_bytes(inverted: bool = False, size: int = 64) -> bytes:
    img = Image.new("RGB", (size, size))
    px = img.load()
    for x in range(size):
        for y in range(size):
            dark = x < size // 2
            if inverted:
                dark = not dark
            px[x, y] = (0, 0, 0) if dark else (255, 255, 255)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_cover_hash_similarity() -> None:
    a = _pattern_bytes()
    a_big = _pattern_bytes(size=128)
    b = _pattern_bytes(inverted=True)
    ha, ha_big, hb = image_average_hash(a), image_average_hash(a_big), image_average_hash(b)
    assert ha is not None and ha_big is not None and hb is not None
    assert hash_distance(ha, ha_big) <= 10
    assert hash_distance(ha, hb) > 10
    assert covers_look_same(a, a_big) is True
    assert covers_look_same(a, b) is False
    assert covers_look_same(b"not an image", a) is None


def _issue_payload(issue_id: int, number: str, cover_date: str) -> dict:
    return {
        "status_code": 1,
        "results": {
            "id": issue_id,
            "issue_number": number,
            "name": f"Issue {number}",
            "cover_date": cover_date,
            "description": "<p>desc</p>",
            "site_detail_url": "https://example.com/issue",
            "person_credits": [],
            "image": {"super_url": "https://img.example.com/cover.png"},
            "volume": {"id": 42, "name": "Batman"},
        },
    }


async def _setup_library(tmp_path: Path, cbz_name: str, first_page: bytes, sidecar: str | None):
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    run_migrations(db_url)
    engine = create_async_engine_with_wal(db_url)
    session_factory = create_session_factory(engine)
    root = tmp_path / "comics"
    series_dir = root / "Batman"
    series_dir.mkdir(parents=True)
    with zipfile.ZipFile(series_dir / cbz_name, "w") as zf:
        zf.writestr("001.png", first_page)
    if sidecar:
        (series_dir / cbz_name.replace(".cbz", ".xml")).write_text(sidecar, encoding="utf-8")
    return engine, session_factory, root


@respx.mock
async def test_cover_mismatch_rejects_auto_match(tmp_path: Path) -> None:
    local_cover = _pattern_bytes()
    remote_cover = _pattern_bytes(inverted=True)
    engine, session_factory, root = await _setup_library(
        tmp_path, "Batman #001 (2016).cbz", local_cover, None
    )
    respx.get("https://comicvine.gamespot.com/api/search/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [{"id": 42, "name": "Batman", "publisher": {"name": "DC"}}],
            },
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issues/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [
                    {"id": 111, "issue_number": "1", "name": "I1", "cover_date": "2016-01-01"}
                ],
            },
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issue/4000-111/").mock(
        return_value=httpx.Response(200, json=_issue_payload(111, "1", "2016-01-01"))
    )
    respx.get("https://img.example.com/cover.png").mock(
        return_value=httpx.Response(
            200, content=remote_cover, headers={"content-type": "image/png"}
        )
    )

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)
            async with httpx.AsyncClient() as client:
                cv = ComicVineProvider(
                    api_key="k",
                    http_client=client,
                    rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
                )
                matched = await auto_match_comic_library(session, lib, cv, client)
            assert matched == 0
            item = (await session.execute(select(Item))).scalar_one()
            assert item.state == "unmatched"
            assert not (root / "Batman" / "Batman #001 (2016).xml").exists()
    finally:
        await engine.dispose()


@respx.mock
async def test_date_ranking_picks_closest_issue(tmp_path: Path) -> None:
    cover = _pattern_bytes()
    sidecar = (
        "<ComicInfo><Series>Batman</Series><Number>1</Number>"
        "<Year>2016</Year><Month>9</Month></ComicInfo>"
    )
    engine, session_factory, root = await _setup_library(
        tmp_path, "Batman #001 (2016).cbz", cover, sidecar
    )
    respx.get("https://comicvine.gamespot.com/api/search/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [{"id": 42, "name": "Batman", "publisher": {"name": "DC"}}],
            },
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issues/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [
                    {"id": 111, "issue_number": "1", "name": "Jan", "cover_date": "2016-01-15"},
                    {"id": 222, "issue_number": "1", "name": "Sep", "cover_date": "2016-09-15"},
                ],
            },
        )
    )
    for iid, d in [(111, "2016-01-15"), (222, "2016-09-15")]:
        respx.get(f"https://comicvine.gamespot.com/api/issue/4000-{iid}/").mock(
            return_value=httpx.Response(200, json=_issue_payload(iid, "1", d))
        )
    respx.get("https://img.example.com/cover.png").mock(
        return_value=httpx.Response(200, content=cover, headers={"content-type": "image/png"})
    )

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)
            async with httpx.AsyncClient() as client:
                cv = ComicVineProvider(
                    api_key="k",
                    http_client=client,
                    rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
                )
                matched = await auto_match_comic_library(session, lib, cv, client)
            assert matched == 1
            item = (await session.execute(select(Item))).scalar_one()
            assert json.loads(item.provider_ids_json)["comicvine_issue"] == "222"
    finally:
        await engine.dispose()


@respx.mock
async def test_volume_scoring_prefers_format_match(tmp_path: Path) -> None:
    cover = _pattern_bytes()
    engine, session_factory, root = await _setup_library(
        tmp_path, "Batman TPB #001 (2016).cbz", cover, None
    )
    respx.get("https://comicvine.gamespot.com/api/search/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [
                    {
                        "id": 1,
                        "name": "Batman",
                        "start_year": "1990",
                        "format": "Comic",
                        "publisher": {"name": "DC"},
                    },
                    {
                        "id": 2,
                        "name": "Batman",
                        "start_year": "2016",
                        "format": "Trade Paperback",
                        "publisher": {"name": "DC"},
                    },
                ],
            },
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issues/").mock(
        return_value=httpx.Response(
            200,
            json={
                "status_code": 1,
                "results": [
                    {"id": 111, "issue_number": "1", "name": "I1", "cover_date": "2016-01-01"}
                ],
            },
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issue/4000-111/").mock(
        return_value=httpx.Response(200, json=_issue_payload(111, "1", "2016-01-01"))
    )
    respx.get("https://img.example.com/cover.png").mock(
        return_value=httpx.Response(200, content=cover, headers={"content-type": "image/png"})
    )

    try:
        async with session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)
            async with httpx.AsyncClient() as client:
                cv = ComicVineProvider(
                    api_key="k",
                    http_client=client,
                    rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
                )
                matched = await auto_match_comic_library(session, lib, cv, client)
            assert matched == 1
            item = (await session.execute(select(Item))).scalar_one()
            assert json.loads(item.provider_ids_json)["comicvine_volume"] == "2"
    finally:
        await engine.dispose()


async def test_comic_detail_edit_persists_extended_fields(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from metashelf.config import Settings
    from metashelf.main import create_app

    cover = _pattern_bytes()
    engine, _sf, root = await _setup_library(tmp_path, "Batman #001 (2016).cbz", cover, None)
    await engine.dispose()

    app = create_app(settings=Settings(config_dir=tmp_path / "appconfig"))
    with TestClient(app) as client:
        async with app.state.session_factory() as session:
            lib = Library(name="Comics", type="comic", root_path=str(root))
            session.add(lib)
            await session.commit()
            await scan_comic_library(session, lib)
            item = (await session.execute(select(Item))).scalar_one()
            item_id = item.id

        r = client.get(f"/comics/{item_id}")
        assert r.status_code == 200
        assert 'name="story_arc"' in r.text
        assert 'name="characters"' in r.text
        assert 'name="imprint"' in r.text

        r = client.post(
            f"/comics/{item_id}/edit",
            data={
                "title": "T",
                "series": "Batman",
                "number": "1",
                "volume": "",
                "year": "2016",
                "month": "9",
                "day": "15",
                "count": "12",
                "publisher": "DC",
                "imprint": "Vertigo",
                "writers": "",
                "artists": "",
                "characters": "Batman, Robin",
                "teams": "Justice League",
                "locations": "Gotham City",
                "story_arc": "I Am Gotham",
                "series_group": "Batman (2016)",
                "language_iso": "en",
                "format": "Comic",
                "summary": "S",
                "notes": "N",
            },
        )
        assert r.status_code == 200
        assert "I Am Gotham" in r.text

        async with app.state.session_factory() as session:
            item = await session.get(Item, item_id)
            assert item is not None
            from metashelf.domain.models import ComicMetadata

            meta = ComicMetadata.model_validate_json(item.metadata_json)
            assert meta.imprint == "Vertigo"
            assert meta.story_arc == "I Am Gotham"
            assert meta.characters == ["Batman", "Robin"]
            assert meta.count == 12
            assert (meta.month, meta.day) == (9, 15)
            assert meta.notes == "N"
