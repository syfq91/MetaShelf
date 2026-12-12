"""Shared artwork row upsert helper for matching/save paths."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork


async def upsert_artwork(
    session: AsyncSession,
    *,
    item_id: int,
    art_type: str,
    rel_path: str,
    source_url: str | None,
    width: int | None,
    height: int | None,
) -> None:
    """Insert or update the single artwork row for an item/type pair."""
    existing = (
        await session.execute(
            select(Artwork).where(
                Artwork.item_id == item_id,
                Artwork.type == art_type,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            Artwork(
                item_id=item_id,
                type=art_type,
                rel_path=rel_path,
                source_url=source_url,
                width=width,
                height=height,
            )
        )
        return
    existing.rel_path = rel_path
    existing.source_url = source_url
    existing.width = width
    existing.height = height
