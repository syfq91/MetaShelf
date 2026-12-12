"""TV show, season, and episode library scanner."""

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import (
    ArtworkType,
    EpisodeMetadata,
    ItemKind,
    ItemState,
    SeasonMetadata,
    ShowMetadata,
)
from metashelf.readers.kodi_nfo_tv import read_episode_nfo, read_tvshow_nfo
from metashelf.scanner._common import (
    VIDEO_EXTENSIONS,
    ScanStats,
    is_ignored_video,
    is_unchanged,
    upsert_item,
)
from metashelf.scanner.parser import parse_show_folder_name, parse_tv_episode_filename
from metashelf.services.fs import collect_files, path_exists, path_is_dir, resolve_path

logger = logging.getLogger(__name__)


def _show_dir_for_episode(root: Path, video_path: Path) -> Path:
    """Resolve the show folder directly under root."""
    rel_parts = video_path.relative_to(root).parts
    if len(rel_parts) >= 2:
        return root / rel_parts[0]
    return video_path.parent


def find_tvshow_artwork(show_dir: Path) -> dict[str, Path]:
    """Find existing show-level artwork (poster, fanart, banner, logo)."""
    found: dict[str, Path] = {}
    for art_type, names in [
        (ArtworkType.POSTER.value, ["poster.jpg", "poster.png"]),
        (ArtworkType.FANART.value, ["fanart.jpg", "fanart.png"]),
        (ArtworkType.BANNER.value, ["banner.jpg", "banner.png"]),
        (ArtworkType.LOGO.value, ["clearlogo.png", "logo.png"]),
    ]:
        for name in names:
            p = show_dir / name
            if p.is_file():
                found[art_type] = p
                break
    return found


def find_season_poster(show_dir: Path, season_number: int) -> Path | None:
    """Find existing seasonNN-poster.jpg (or season-specials-poster.jpg for season 0)."""
    candidates = [
        show_dir / f"season{season_number:02d}-poster.jpg",
        show_dir / f"season{season_number:02d}-poster.png",
    ]
    if season_number == 0:
        candidates.append(show_dir / "season-specials-poster.jpg")
    for c in candidates:
        if c.is_file():
            return c
    return None


def find_episode_thumb(video_path: Path) -> Path | None:
    """Find existing <episode>-thumb.jpg next to the episode video."""
    for ext in (".jpg", ".png"):
        p = video_path.parent / f"{video_path.stem}-thumb{ext}"
        if p.is_file():
            return p
    return None


async def _upsert_artwork(
    session: AsyncSession,
    item_id: int,
    art_type: str,
    rel_path: str,
) -> None:
    existing = (
        await session.execute(
            select(Artwork).where(Artwork.item_id == item_id, Artwork.type == art_type)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(Artwork(item_id=item_id, type=art_type, rel_path=rel_path))
    else:
        existing.rel_path = rel_path


async def _ensure_show(
    session: AsyncSession,
    library: Library,
    by_rel_path: dict[str, Item],
    show_rel: str,
    show_dir: Path,
    parsed_ep: Any,
) -> Item:
    existing = by_rel_path.get(show_rel)
    if existing is not None:
        return existing

    parsed_show = parse_show_folder_name(show_dir.name)
    show_meta = ShowMetadata(
        title=parsed_show.title or parsed_ep.show_title,
        year=parsed_show.year or parsed_ep.year,
    )
    provider_ids: dict[str, str] = {}
    state = ItemState.UNMATCHED.value
    tvshow_nfo = show_dir / "tvshow.nfo"
    nfo_mtime = tvshow_nfo.stat().st_mtime if tvshow_nfo.is_file() else None
    if tvshow_nfo.is_file():
        try:
            show_meta = read_tvshow_nfo(tvshow_nfo).metadata
            provider_ids = _provider_ids(show_meta)
            if provider_ids or show_meta.plot:
                state = ItemState.MATCHED.value
        except Exception:
            logger.warning("Failed to parse existing TV sidecar", exc_info=True)
            state = ItemState.ERROR.value

    item, _ = await upsert_item(
        session,
        library_id=library.id,
        kind=ItemKind.SHOW.value,
        rel_path=show_rel,
        existing=None,
        title=show_meta.title,
        year=show_meta.year,
        state=state,
        provider_ids_json=json.dumps(provider_ids),
        metadata_json=show_meta.model_dump_json(),
        sidecar_mtime=nfo_mtime,
    )
    by_rel_path[show_rel] = item
    return item


def _provider_ids(meta: EpisodeMetadata | ShowMetadata) -> dict[str, str]:
    provider_ids: dict[str, str] = {}
    if meta.tmdb_id:
        provider_ids["tmdb"] = meta.tmdb_id
    if meta.tvdb_id:
        provider_ids["tvdb"] = meta.tvdb_id
    if meta.imdb_id:
        provider_ids["imdb"] = meta.imdb_id
    return provider_ids


async def _ensure_season(
    session: AsyncSession,
    library: Library,
    by_rel_path: dict[str, Item],
    show_rel: str,
    show_item: Item,
    season_num: int,
) -> Item:
    season_rel = f"{show_rel}::season:{season_num:02d}"
    existing = by_rel_path.get(season_rel)
    if existing is not None:
        return existing

    title = "Specials" if season_num == 0 else f"Season {season_num:02d}"
    meta = SeasonMetadata(season_number=season_num, title=title)
    item, _ = await upsert_item(
        session,
        library_id=library.id,
        kind=ItemKind.SEASON.value,
        rel_path=season_rel,
        existing=None,
        parent_id=show_item.id,
        title=title,
        year=show_item.year,
        state=ItemState.UNMATCHED.value,
        provider_ids_json="{}",
        metadata_json=meta.model_dump_json(),
        sidecar_mtime=None,
    )
    by_rel_path[season_rel] = item
    return item


def _load_episode_metadata(
    ep_nfo: Path,
    ep_nums: list[int],
    show_title: str,
    season_num: int,
) -> tuple[EpisodeMetadata, dict[str, str], str]:
    label = f"S{season_num:02d}" + "".join(f"E{num:02d}" for num in ep_nums)
    meta = EpisodeMetadata(
        title=label,
        show_title=show_title,
        season=season_num,
        episode=ep_nums[0],
        episodes=ep_nums,
    )
    provider_ids: dict[str, str] = {}
    state = ItemState.UNMATCHED.value
    if ep_nfo.is_file():
        try:
            parsed = read_episode_nfo(ep_nfo)
            first_ep = parsed.episodes[0]
            first_ep.episodes = [ep.episode for ep in parsed.episodes] or ep_nums
            meta = first_ep
            provider_ids = _provider_ids(meta)
            if provider_ids or meta.plot:
                state = ItemState.MATCHED.value
        except Exception:
            logger.warning("Failed to parse existing TV sidecar", exc_info=True)
            state = ItemState.ERROR.value
    return meta, provider_ids, state


async def scan_tv_library(session: AsyncSession, library: Library) -> ScanStats:
    """Scan a TV library root incrementally into show -> season -> episode hierarchy."""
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
        show_dir = _show_dir_for_episode(root, video_path)
        show_rel = show_dir.relative_to(root).as_posix()
        parsed_ep = parse_tv_episode_filename(video_path.relative_to(root).as_posix())

        show_item = await _ensure_show(session, library, by_rel_path, show_rel, show_dir, parsed_ep)
        for art_type, art_path in find_tvshow_artwork(show_dir).items():
            await _upsert_artwork(
                session,
                show_item.id,
                art_type,
                art_path.relative_to(root).as_posix(),
            )

        season_num = parsed_ep.season
        season_item = await _ensure_season(
            session, library, by_rel_path, show_rel, show_item, season_num
        )
        season_poster = find_season_poster(show_dir, season_num)
        if season_poster is not None:
            await _upsert_artwork(
                session,
                season_item.id,
                ArtworkType.POSTER.value,
                season_poster.relative_to(root).as_posix(),
            )

        ep_rel = video_path.relative_to(root).as_posix()
        stat = video_path.stat()
        ep_nfo = video_path.with_suffix(".nfo")
        nfo_mtime = ep_nfo.stat().st_mtime if ep_nfo.is_file() else None

        existing_ep = by_rel_path.get(ep_rel)
        if is_unchanged(
            existing_ep,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
            sidecar_mtime=nfo_mtime,
        ):
            stats.skipped += 1
            continue

        ep_meta, ep_provider_ids, ep_state = _load_episode_metadata(
            ep_nfo, parsed_ep.episodes, show_item.title, season_num
        )
        ep_item, added = await upsert_item(
            session,
            library_id=library.id,
            kind=ItemKind.EPISODE.value,
            rel_path=ep_rel,
            existing=existing_ep,
            parent_id=season_item.id,
            title=ep_meta.title,
            year=show_item.year,
            state=ep_state,
            provider_ids_json=json.dumps(ep_provider_ids),
            metadata_json=ep_meta.model_dump_json(),
            sidecar_mtime=nfo_mtime,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
        )
        by_rel_path[ep_rel] = ep_item
        if added:
            stats.added += 1
        else:
            stats.updated += 1

        thumb = find_episode_thumb(video_path)
        if thumb is not None:
            await _upsert_artwork(
                session,
                ep_item.id,
                ArtworkType.THUMB.value,
                thumb.relative_to(root).as_posix(),
            )

    await session.commit()
    return stats
