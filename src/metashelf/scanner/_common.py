"""Shared scanner constants and helpers."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item
from metashelf.domain.models import ItemState


@dataclass
class ScanStats:
    """Counts from a library scan run."""

    added: int = 0
    updated: int = 0
    skipped: int = 0


VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".wmv", ".ts", ".webm"}
IGNORED_FILENAMES = {"sample", "trailer"}


def is_ignored_video(path: Path) -> bool:
    """Return True for sample/trailer files that should not be indexed."""
    stem_lower = path.stem.lower()
    return any(tok == stem_lower or stem_lower.endswith(f"-{tok}") for tok in IGNORED_FILENAMES)


def is_unchanged(
    existing: Item | None,
    *,
    media_mtime: float,
    media_size: int,
    sidecar_mtime: float | None,
) -> bool:
    """Return True when an indexed item matches the file's current mtime/size."""
    return (
        existing is not None
        and existing.media_mtime == media_mtime
        and existing.media_size == media_size
        and existing.sidecar_mtime == sidecar_mtime
    )


async def upsert_item(
    session: AsyncSession,
    *,
    library_id: int,
    kind: str,
    rel_path: str,
    existing: Item | None,
    title: str,
    year: int | None,
    state: str,
    provider_ids_json: str,
    metadata_json: str,
    sidecar_mtime: float | None,
    media_mtime: float | None = None,
    media_size: int | None = None,
    parent_id: int | None = None,
    update_provider_ids: bool = False,
) -> tuple[Item, bool]:
    """Insert or update a scanned item, preserving dirty user edits."""
    if existing is None:
        item = Item(
            library_id=library_id,
            kind=kind,
            parent_id=parent_id,
            rel_path=rel_path,
            title=title,
            year=year,
            state=state,
            provider_ids_json=provider_ids_json,
            metadata_json=metadata_json,
            sidecar_mtime=sidecar_mtime,
            media_mtime=media_mtime,
            media_size=media_size,
        )
        session.add(item)
        await session.flush()
        return item, True

    if existing.state != ItemState.DIRTY.value:
        existing.title = title
        existing.year = year
        existing.state = state
        existing.metadata_json = metadata_json
        if update_provider_ids:
            existing.provider_ids_json = provider_ids_json
    if parent_id is not None:
        existing.parent_id = parent_id
    existing.sidecar_mtime = sidecar_mtime
    if media_mtime is not None:
        existing.media_mtime = media_mtime
    if media_size is not None:
        existing.media_size = media_size
    return existing, False


async def link_artwork_path(
    session: AsyncSession,
    item_id: int,
    art_type: str,
    rel_path: str,
) -> None:
    """Point an artwork row at a sidecar found on disk without touching metadata."""
    existing = (
        await session.execute(
            select(Artwork).where(Artwork.item_id == item_id, Artwork.type == art_type)
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(Artwork(item_id=item_id, type=art_type, rel_path=rel_path))
    else:
        existing.rel_path = rel_path
