"""Shared helpers for manual Google Books search & metadata apply (ebooks and comics)."""

import logging
from pathlib import Path

import httpx
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Item
from metashelf.domain.models import ArtworkType
from metashelf.providers.cache import ProviderResponseCache
from metashelf.providers.googlebooks import GoogleBooksProvider
from metashelf.services.artwork_store import upsert_artwork
from metashelf.services.fs import resolve_path
from metashelf.services.settings_store import SETTING_GOOGLE_BOOKS_KEY, get_setting_value
from metashelf.writers.artwork import ArtworkDownloadError, download_artwork

logger = logging.getLogger(__name__)


async def get_google_books_provider(request: Request, session: AsyncSession) -> GoogleBooksProvider:
    """Build a GoogleBooksProvider using app HTTP client, API key, and DB response cache."""
    http_client: httpx.AsyncClient = request.app.state.http_client
    settings = request.app.state.settings
    api_key = await get_setting_value(
        session, SETTING_GOOGLE_BOOKS_KEY, settings.google_books_api_key
    )
    return GoogleBooksProvider(
        http_client=http_client,
        api_key=api_key,
        cache=ProviderResponseCache(session),
    )


async def save_googlebooks_cover(
    session: AsyncSession,
    http_client: httpx.AsyncClient,
    provider: GoogleBooksProvider,
    item: Item,
    kind: str,
    provider_id: str,
    cover_path: Path,
    root: Path,
) -> None:
    """Download and upsert cover artwork from Google Books if available."""
    arts = await provider.artwork(kind, provider_id)
    if not arts:
        return
    try:
        dl = await download_artwork(http_client, arts[0].url, cover_path)
    except ArtworkDownloadError as exc:
        logger.warning("Google Books cover download failed: %s", exc)
        return

    resolved_cover = await resolve_path(cover_path)
    resolved_root = await resolve_path(root)
    await upsert_artwork(
        session,
        item_id=item.id,
        art_type=ArtworkType.COVER.value,
        rel_path=str(resolved_cover.relative_to(resolved_root)),
        source_url=arts[0].url,
        width=dl.width,
        height=dl.height,
    )
