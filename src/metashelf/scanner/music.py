"""Music library scanner using folder structure and mutagen audio tags."""

import json
import logging
import re
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import (
    AlbumMetadata,
    ArtistMetadata,
    ArtworkType,
    ItemKind,
    ItemState,
    TrackInfo,
    TrackMetadata,
)
from metashelf.readers.kodi_nfo_music import read_album_nfo, read_artist_nfo
from metashelf.scanner._common import ScanStats, upsert_item
from metashelf.services.fs import collect_files, path_exists, path_is_dir, resolve_path

logger = logging.getLogger(__name__)
AUDIO_EXTENSIONS = {".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wav", ".wv"}
_YEAR_RE = re.compile(r"\((\d{4})\)\s*$")
_TRACK_PREFIX_RE = re.compile(r"^(\d{1,3})\s*[-._]\s*(.+)$")


def _first_tag(tags: Any, key: str) -> str:
    if not tags:
        return ""
    val = tags.get(key)
    if isinstance(val, list) and val:
        return str(val[0]).strip()
    if val is not None:
        return str(val).strip()
    return ""


def _parse_int_slash(raw: str, default: int = 1) -> int:
    if not raw:
        return default
    head = raw.split("/")[0].strip()
    return int(head) if head.isdigit() else default


def _parse_year(raw: str) -> int | None:
    if raw and len(raw) >= 4 and raw[:4].isdigit():
        return int(raw[:4])
    return None


def _strip_folder_year(name: str) -> tuple[str, int | None]:
    m = _YEAR_RE.search(name)
    if m:
        return name[: m.start()].strip(), int(m.group(1))
    return name.strip(), None


def read_audio_tags(path: Path) -> TrackMetadata:
    """Read embedded audio tags via mutagen with filename fallback."""
    track_num = 1
    title = path.stem
    m = _TRACK_PREFIX_RE.match(path.stem)
    if m:
        track_num = int(m.group(1))
        title = m.group(2).strip()

    try:
        audio = MutagenFile(path, easy=True)
    except Exception:
        logger.warning("Failed to parse/read music sidecar or audio tags", exc_info=True)
        audio = None

    if audio is None:
        return TrackMetadata(title=title, track_number=track_num)

    duration_ms = (
        int(audio.info.length * 1000)
        if getattr(audio, "info", None) and getattr(audio.info, "length", None)
        else None
    )
    tags = getattr(audio, "tags", None)
    tag_title = _first_tag(tags, "title") or title
    tag_artist = _first_tag(tags, "albumartist") or _first_tag(tags, "artist")
    tag_album = _first_tag(tags, "album")
    tag_track = _parse_int_slash(_first_tag(tags, "tracknumber"), default=track_num)
    tag_disc = _parse_int_slash(_first_tag(tags, "discnumber"), default=1)
    tag_year = _parse_year(_first_tag(tags, "date") or _first_tag(tags, "year"))

    return TrackMetadata(
        title=tag_title,
        artist=tag_artist,
        album=tag_album,
        track_number=tag_track,
        disc_number=tag_disc,
        duration_ms=duration_ms,
        year=tag_year,
    )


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


def _dirs_for_track(root: Path, audio_path: Path) -> tuple[Path, Path]:
    parts = audio_path.relative_to(root).parts
    if len(parts) >= 3:
        return root / parts[0], root / parts[0] / parts[1]
    if len(parts) == 2:
        return root, root / parts[0]
    return root, root


async def _ensure_artist(
    session: AsyncSession,
    library: Library,
    by_rel_path: dict[str, Item],
    artist_dir: Path,
    root: Path,
    track_meta: TrackMetadata,
) -> Item:
    artist_rel = artist_dir.relative_to(root).as_posix() if artist_dir != root else "__root__"
    existing = by_rel_path.get(artist_rel)
    if existing is not None:
        return existing

    artist_name = track_meta.artist if artist_dir == root and track_meta.artist else artist_dir.name
    meta = ArtistMetadata(name=artist_name, sort_name=artist_name)
    provider_ids: dict[str, str] = {}
    state = ItemState.UNMATCHED.value
    artist_nfo = artist_dir / "artist.nfo"
    if artist_nfo.is_file():
        try:
            meta = read_artist_nfo(artist_nfo).metadata
            if meta.musicbrainz_artist_id:
                provider_ids["musicbrainz"] = meta.musicbrainz_artist_id
                state = ItemState.MATCHED.value
        except Exception:
            logger.warning(
                "Failed to parse/read music sidecar or audio tags",
                exc_info=True,
            )
            state = ItemState.ERROR.value

    item, _ = await upsert_item(
        session,
        library_id=library.id,
        kind=ItemKind.ARTIST.value,
        rel_path=artist_rel,
        existing=None,
        title=meta.name or artist_name,
        year=None,
        state=state,
        provider_ids_json=json.dumps(provider_ids),
        metadata_json=meta.model_dump_json(),
        sidecar_mtime=artist_nfo.stat().st_mtime if artist_nfo.is_file() else None,
    )
    by_rel_path[artist_rel] = item
    return item


async def _ensure_album(
    session: AsyncSession,
    library: Library,
    by_rel_path: dict[str, Item],
    album_dir: Path,
    root: Path,
    artist_item: Item,
    track_meta: TrackMetadata,
) -> Item:
    album_rel = album_dir.relative_to(root).as_posix() if album_dir != root else "__album__"
    existing = by_rel_path.get(album_rel)
    if existing is not None:
        return existing

    folder_title, folder_year = _strip_folder_year(album_dir.name)
    album_title = track_meta.album or folder_title
    meta = AlbumMetadata(
        title=album_title,
        artist=artist_item.title,
        year=track_meta.year or folder_year,
    )
    provider_ids: dict[str, str] = {}
    state = ItemState.UNMATCHED.value
    album_nfo = album_dir / "album.nfo"
    if album_nfo.is_file():
        try:
            meta = read_album_nfo(album_nfo).metadata
            if meta.musicbrainz_album_id:
                provider_ids["musicbrainz"] = meta.musicbrainz_album_id
                state = ItemState.MATCHED.value
        except Exception:
            logger.warning(
                "Failed to parse/read music sidecar or audio tags",
                exc_info=True,
            )
            state = ItemState.ERROR.value

    item, _ = await upsert_item(
        session,
        library_id=library.id,
        kind=ItemKind.ALBUM.value,
        rel_path=album_rel,
        existing=None,
        parent_id=artist_item.id,
        title=meta.title or album_title,
        year=meta.year,
        state=state,
        provider_ids_json=json.dumps(provider_ids),
        metadata_json=meta.model_dump_json(),
        sidecar_mtime=album_nfo.stat().st_mtime if album_nfo.is_file() else None,
    )
    by_rel_path[album_rel] = item
    return item


async def _adopt_artist_artwork(
    session: AsyncSession,
    item: Item,
    artist_dir: Path,
    root: Path,
) -> None:
    for art_type, names in (
        (ArtworkType.COVER.value, ["folder.jpg", "folder.png", "poster.jpg"]),
        (ArtworkType.FANART.value, ["fanart.jpg", "fanart.png"]),
    ):
        for fname in names:
            path = artist_dir / fname
            if path.is_file():
                await _upsert_artwork(session, item.id, art_type, path.relative_to(root).as_posix())
                break


async def _adopt_album_artwork(
    session: AsyncSession,
    item: Item,
    album_dir: Path,
    root: Path,
) -> None:
    for fname in ("folder.jpg", "cover.jpg", "folder.png", "cover.png"):
        path = album_dir / fname
        if path.is_file():
            await _upsert_artwork(
                session,
                item.id,
                ArtworkType.COVER.value,
                path.relative_to(root).as_posix(),
            )
            break


async def scan_music_library(session: AsyncSession, library: Library) -> ScanStats:
    """Scan a music library root incrementally into artist -> album -> track hierarchy."""
    root = await resolve_path(library.root_path)
    stats = ScanStats()
    if not await path_exists(root) or not await path_is_dir(root):
        return stats

    existing_rows = (
        (await session.execute(select(Item).where(Item.library_id == library.id))).scalars().all()
    )
    by_rel_path: dict[str, Item] = {item.rel_path: item for item in existing_rows}

    audio_files = await collect_files(
        root,
        lambda p: p.suffix.lower() in AUDIO_EXTENSIONS and not p.name.startswith("."),
    )

    album_tracks_map: dict[int, list[TrackInfo]] = {}

    for audio_path in audio_files:
        artist_dir, album_dir = _dirs_for_track(root, audio_path)
        track_meta = read_audio_tags(audio_path)

        artist_item = await _ensure_artist(
            session, library, by_rel_path, artist_dir, root, track_meta
        )
        await _adopt_artist_artwork(session, artist_item, artist_dir, root)

        album_item = await _ensure_album(
            session, library, by_rel_path, album_dir, root, artist_item, track_meta
        )
        await _adopt_album_artwork(session, album_item, album_dir, root)

        album_tracks_map.setdefault(album_item.id, []).append(
            TrackInfo(
                position=track_meta.track_number,
                disc=track_meta.disc_number,
                title=track_meta.title,
                duration_ms=track_meta.duration_ms,
            )
        )

        track_rel = audio_path.relative_to(root).as_posix()
        stat = audio_path.stat()
        existing_track = by_rel_path.get(track_rel)
        if (
            existing_track is not None
            and existing_track.media_mtime == stat.st_mtime
            and existing_track.media_size == stat.st_size
        ):
            stats.skipped += 1
            continue

        t_item, added = await upsert_item(
            session,
            library_id=library.id,
            kind=ItemKind.TRACK.value,
            rel_path=track_rel,
            existing=existing_track,
            parent_id=album_item.id,
            title=track_meta.title,
            year=track_meta.year,
            state=ItemState.COMPLETE.value,
            provider_ids_json="{}",
            metadata_json=track_meta.model_dump_json(),
            sidecar_mtime=None,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
        )
        by_rel_path[track_rel] = t_item
        if added:
            stats.added += 1
        else:
            stats.updated += 1

    # Sync track lists into AlbumMetadata for disambiguation
    for alb_id, t_list in album_tracks_map.items():
        alb = await session.get(Item, alb_id)
        if alb is not None and alb.state != ItemState.DIRTY.value:
            alb_meta = AlbumMetadata.model_validate_json(alb.metadata_json or "{}")
            alb_meta.tracks = sorted(t_list, key=lambda t: (t.disc, t.position))
            alb.metadata_json = alb_meta.model_dump_json()

    await session.commit()
    return stats
