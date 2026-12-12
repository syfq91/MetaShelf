"""Movie library scanner and NFO adoption."""

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Item, Library
from metashelf.domain.models import ArtworkType, ItemKind, ItemState, MovieMetadata
from metashelf.readers.kodi_nfo_movie import read_movie_nfo
from metashelf.scanner._common import (
    VIDEO_EXTENSIONS,
    ScanStats,
    is_ignored_video,
    is_unchanged,
    link_artwork_path,
    upsert_item,
)
from metashelf.scanner.parser import parse_movie_filename
from metashelf.services.fs import collect_files, path_exists, path_is_dir, resolve_path

logger = logging.getLogger(__name__)


def find_movie_nfo(video_path: Path) -> Path | None:
    """Find an existing NFO sidecar for a movie file (<stem>.nfo or movie.nfo)."""
    by_file = video_path.with_suffix(".nfo")
    if by_file.is_file():
        return by_file
    by_folder = video_path.parent / "movie.nfo"
    if by_folder.is_file():
        return by_folder
    return None


def find_movie_artwork(video_path: Path) -> dict[str, Path]:
    """Find existing poster/fanart files next to a movie."""
    found: dict[str, Path] = {}
    stem = video_path.stem
    parent = video_path.parent

    for art_type, candidates in [
        (
            ArtworkType.POSTER.value,
            [parent / f"{stem}-poster.jpg", parent / f"{stem}-poster.png", parent / "poster.jpg"],
        ),
        (
            ArtworkType.FANART.value,
            [parent / f"{stem}-fanart.jpg", parent / f"{stem}-fanart.png", parent / "fanart.jpg"],
        ),
    ]:
        for c in candidates:
            if c.is_file():
                found[art_type] = c
                break
    return found


def _load_movie_metadata(
    nfo_path: Path | None,
    parsed: Any,
) -> tuple[MovieMetadata, dict[str, str], str]:
    meta = MovieMetadata(title=parsed.title, year=parsed.year)
    provider_ids: dict[str, str] = {}
    state = ItemState.UNMATCHED.value
    if nfo_path is None:
        return meta, provider_ids, state
    try:
        meta = read_movie_nfo(nfo_path).metadata
        if not meta.title:
            meta.title = parsed.title
        if meta.year is None:
            meta.year = parsed.year
        if meta.tmdb_id:
            provider_ids["tmdb"] = meta.tmdb_id
        if meta.imdb_id:
            provider_ids["imdb"] = meta.imdb_id
        if provider_ids or meta.plot:
            state = ItemState.MATCHED.value
    except Exception:
        logger.warning("Failed to parse existing movie NFO sidecar", exc_info=True)
        state = ItemState.ERROR.value
    return meta, provider_ids, state


async def scan_movie_library(session: AsyncSession, library: Library) -> ScanStats:
    """Scan a movie library root incrementally and adopt existing NFO/artwork."""
    root = await resolve_path(library.root_path)
    stats = ScanStats()
    if not await path_exists(root) or not await path_is_dir(root):
        return stats

    existing_rows = (
        (await session.execute(select(Item).where(Item.library_id == library.id))).scalars().all()
    )
    by_rel_path: dict[str, Item] = {item.rel_path: item for item in existing_rows}

    video_files = await collect_files(
        root,
        lambda p: (
            p.suffix.lower() in VIDEO_EXTENSIONS
            and not p.name.startswith(".")
            and not is_ignored_video(p)
        ),
    )

    for video_path in video_files:
        rel_path = video_path.relative_to(root).as_posix()
        stat = video_path.stat()
        nfo_path = find_movie_nfo(video_path)
        nfo_mtime = nfo_path.stat().st_mtime if nfo_path else None

        existing = by_rel_path.get(rel_path)
        if is_unchanged(
            existing,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
            sidecar_mtime=nfo_mtime,
        ):
            stats.skipped += 1
            continue

        parsed = parse_movie_filename(rel_path)
        meta, provider_ids, state = await asyncio.to_thread(_load_movie_metadata, nfo_path, parsed)
        previous_state = existing.state if existing is not None else None
        item, added = await upsert_item(
            session,
            library_id=library.id,
            kind=ItemKind.MOVIE.value,
            rel_path=rel_path,
            existing=existing,
            title=meta.title,
            year=meta.year,
            state=state,
            provider_ids_json=json.dumps(provider_ids),
            metadata_json=meta.model_dump_json(),
            sidecar_mtime=nfo_mtime,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
            update_provider_ids=bool(provider_ids),
        )
        if (
            not added
            and not provider_ids
            and previous_state is not None
            and item.state != ItemState.DIRTY.value
        ):
            item.state = previous_state
        if added:
            stats.added += 1
        else:
            stats.updated += 1

        art_on_disk = find_movie_artwork(video_path)
        if art_on_disk:
            for art_type, art_path in art_on_disk.items():
                await link_artwork_path(
                    session, item.id, art_type, art_path.relative_to(root).as_posix()
                )
            if (
                nfo_path is not None
                and ArtworkType.POSTER.value in art_on_disk
                and item.state == ItemState.MATCHED.value
            ):
                item.state = ItemState.COMPLETE.value

    await session.commit()
    return stats
