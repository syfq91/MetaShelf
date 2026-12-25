"""Shared helpers for media library routers (movies/TV/music/ebooks/comics)."""

import json
from dataclasses import dataclass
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

VARIES_SENTINEL = "__VARIES__"
CUSTOM_SENTINEL = "__CUSTOM__"


@dataclass(frozen=True)
class BulkFieldSpec:
    """Editable field definition for folder-level bulk editing."""

    name: str
    label: str
    kind: str = "text"  # "text" | "textarea" | "int" | "csv" | "select"
    wide: bool = False
    choices: tuple[tuple[str, str], ...] = ()


def split_csv(raw: str) -> list[str]:
    """Split a comma-separated form value into trimmed non-empty parts."""
    return [part.strip() for part in raw.split(",") if part.strip()]


def attach_items_updated_header(response: Any, updates: list[dict[str, Any]]) -> Any:
    """Attach an ``HX-Trigger`` header so the left list pane updates in place."""
    if updates:
        response.headers["HX-Trigger"] = json.dumps({"metashelf:items-updated": {"items": updates}})
    return response


def _format_meta_field(meta: BaseModel, spec: BulkFieldSpec) -> str:
    raw = getattr(meta, spec.name, None)
    if spec.kind == "csv":
        return ", ".join(raw) if isinstance(raw, list) else ""
    if spec.kind == "int":
        return "" if raw is None else str(raw)
    return "" if raw is None else str(raw)


def _preview_label(value: str, count: int, item_label: str) -> str:
    if value == "":
        text = "(empty)"
    else:
        single_line = " ".join(value.split())
        text = single_line if len(single_line) <= 72 else f"{single_line[:69]}..."
    if count == 1:
        return f"{text} — {item_label}"
    return f"{text} ({count} items)"


async def load_folder_items(
    session: AsyncSession,
    kind: str,
    folder_name: str,
    *,
    order_by_rel_path: bool = False,
) -> list[Item]:
    """Return all items of ``kind`` belonging to top-level ``folder_name``."""
    order_col = Item.rel_path.asc() if order_by_rel_path else Item.title.asc()
    rows = (
        (await session.execute(select(Item).where(Item.kind == kind).order_by(order_col)))
        .scalars()
        .all()
    )
    return [item for item in rows if folder_group_name(item.rel_path) == folder_name]


def build_bulk_fields[MetaT: BaseModel](
    items: list[Item],
    meta_type: type[MetaT],
    specs: tuple[BulkFieldSpec, ...],
) -> list[dict[str, Any]]:
    """Compute uniform vs ``*varies*`` state and dropdown options for each field."""
    parsed = [(item, meta_type.model_validate_json(item.metadata_json or "{}")) for item in items]
    fields: list[dict[str, Any]] = []
    for spec in specs:
        counts: dict[str, int] = {}
        first_label: dict[str, str] = {}
        for item, meta in parsed:
            val = _format_meta_field(meta, spec)
            counts[val] = counts.get(val, 0) + 1
            if val not in first_label:
                first_label[val] = item.title or Path(item.rel_path).stem

        if len(counts) <= 1:
            uniform_val = next(iter(counts), "")
            fields.append(
                {
                    "name": spec.name,
                    "label": spec.label,
                    "kind": spec.kind,
                    "wide": spec.wide,
                    "choices": spec.choices,
                    "varies": False,
                    "value": uniform_val,
                    "options": [],
                }
            )
        else:
            options = [
                {
                    "value": val,
                    "label": _preview_label(val, count, first_label[val]),
                }
                for val, count in counts.items()
            ]
            fields.append(
                {
                    "name": spec.name,
                    "label": spec.label,
                    "kind": spec.kind,
                    "wide": spec.wide,
                    "choices": spec.choices,
                    "varies": True,
                    "value": "",
                    "options": options,
                }
            )
    return fields


def resolve_bulk_updates(
    form_data: Any,
    specs: tuple[BulkFieldSpec, ...],
) -> dict[str, Any]:
    """Extract only fields the user changed away from ``*varies*``."""
    updates: dict[str, Any] = {}
    for spec in specs:
        if spec.name not in form_data:
            continue
        raw = str(form_data.get(spec.name) or "")
        if raw == VARIES_SENTINEL:
            continue
        if raw == CUSTOM_SENTINEL:
            raw = str(form_data.get(f"{spec.name}__custom") or "")
        raw = raw.strip()
        if spec.kind == "csv":
            updates[spec.name] = split_csv(raw)
        elif spec.kind == "int":
            updates[spec.name] = int(raw) if raw.isdigit() else None
        else:
            updates[spec.name] = raw
    return updates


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
