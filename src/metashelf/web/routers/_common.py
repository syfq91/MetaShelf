"""Shared helpers for media library routers (movies/TV/music/ebooks/comics)."""

from pathlib import Path
from typing import Any

from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item, Library
from metashelf.services.grouping import folder_group_name
from metashelf.services.paths import PathTraversalError, resolve_within_root


def split_csv(raw: str) -> list[str]:
    """Split a comma-separated form value into trimmed non-empty parts."""
    return [part.strip() for part in raw.split(",") if part.strip()]


async def detail_context[MetaT: BaseModel](
    session: AsyncSession,
    item: Item,
    meta_type: type[MetaT],
    toast: str | None = None,
) -> dict[str, Any]:
    """Template context for a media detail pane: item, parsed metadata, artwork map."""
    arts = (
        (await session.execute(select(Artwork).where(Artwork.item_id == item.id))).scalars().all()
    )
    art_map = {a.type: a for a in arts}
    meta = meta_type.model_validate_json(item.metadata_json or "{}")
    return {
        "item": item,
        "meta": meta,
        "art_map": art_map,
        "toast": toast,
    }


def group_by_folder[MetaT: BaseModel](
    items: list[Item],
    meta_type: type[MetaT],
) -> list[tuple[str, list[tuple[Item, MetaT]]]]:
    """Group items by their on-disk parent folder, parsing each item's metadata."""
    groups: dict[str, list[tuple[Item, MetaT]]] = {}
    for item in items:
        meta = meta_type.model_validate_json(item.metadata_json or "{}")
        group_name = folder_group_name(item.rel_path)
        groups.setdefault(group_name, []).append((item, meta))
    return sorted(groups.items(), key=lambda pair: pair[0].lower())


async def serve_artwork(session: AsyncSession, item_id: int, art_type: str) -> FileResponse:
    """Serve an artwork image for an item, confined to its library root."""
    item = await session.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    library = await session.get(Library, item.library_id)
    if library is None:
        raise HTTPException(status_code=404, detail="Library not found")
    art = (
        await session.execute(
            select(Artwork).where(Artwork.item_id == item.id, Artwork.type == art_type)
        )
    ).scalar_one_or_none()
    if art is None:
        raise HTTPException(status_code=404, detail="Artwork not found")

    try:
        file_path = resolve_within_root(art.rel_path, Path(library.root_path))
    except PathTraversalError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Artwork file missing on disk")
    return FileResponse(file_path)
