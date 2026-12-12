"""Ebook ISBN-first matching and sidecar writing."""

import json
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Item, Library
from metashelf.domain.models import ArtworkType, EbookMetadata, ItemKind, ItemState
from metashelf.providers.base import SearchQuery
from metashelf.providers.googlebooks import GoogleBooksProvider
from metashelf.providers.openlibrary import OpenLibraryProvider
from metashelf.readers.opf_ebook import read_opf_file
from metashelf.services.artwork_store import upsert_artwork
from metashelf.services.fs import resolve_path
from metashelf.services.library_prefs import get_library_prefs
from metashelf.services.paths import resolve_within_root
from metashelf.writers.artwork import ArtworkDownloadError, download_artwork
from metashelf.writers.opf_ebook import write_opf

logger = logging.getLogger(__name__)


async def _fetch_ebook_candidate(
    ol: OpenLibraryProvider,
    gb: GoogleBooksProvider | None,
    query: SearchQuery,
    lang: str,
) -> tuple[EbookMetadata, dict[str, str], str | None] | None:
    ol_cands = await ol.search("ebook", query)
    if ol_cands:
        best = ol_cands[0]
        raw = await ol.fetch("ebook", best.provider_id, lang)
        assert isinstance(raw, EbookMetadata)
        arts = await ol.artwork("ebook", best.provider_id)
        return (
            raw,
            {"openlibrary": raw.openlibrary_id or best.provider_id},
            arts[0].url if arts else None,
        )

    if gb is None:
        return None
    gb_cands = await gb.search("ebook", query)
    if not gb_cands:
        return None
    best = gb_cands[0]
    raw = await gb.fetch("ebook", best.provider_id, lang)
    assert isinstance(raw, EbookMetadata)
    arts = await gb.artwork("ebook", best.provider_id)
    return (
        raw,
        {"googlebooks": raw.googlebooks_id or best.provider_id},
        arts[0].url if arts else None,
    )


def _merge_ebook_metadata(
    fetched: EbookMetadata,
    local_meta: EbookMetadata,
    fallback_title: str,
) -> None:
    """Preserve embedded authors/series/isbn when the provider returned empty values."""
    if not fetched.authors and local_meta.authors:
        fetched.authors = local_meta.authors
    if not fetched.series and local_meta.series:
        fetched.series = local_meta.series
        fetched.series_index = local_meta.series_index
    if not fetched.isbn and local_meta.isbn:
        fetched.isbn = local_meta.isbn
    if not fetched.title:
        fetched.title = local_meta.title or fallback_title


async def auto_match_ebook_library(
    session: AsyncSession,
    library: Library,
    ol: OpenLibraryProvider,
    gb: GoogleBooksProvider | None,
    http_client: httpx.AsyncClient,
) -> int:
    """Auto-match unmatched ebooks using ISBN-first search, then title+author."""
    root = await resolve_path(library.root_path)
    prefs = await get_library_prefs(session, library.id)
    items = (
        (
            await session.execute(
                select(Item).where(
                    Item.library_id == library.id,
                    Item.kind == ItemKind.EBOOK.value,
                    Item.state == ItemState.UNMATCHED.value,
                )
            )
        )
        .scalars()
        .all()
    )

    matched_count = 0
    for item in items:
        pids: dict[str, str] = json.loads(item.provider_ids_json or "{}")
        if pids or item.state == ItemState.DIRTY.value:
            continue

        local_meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
        query = SearchQuery(
            title=local_meta.title or item.title,
            author=local_meta.authors[0] if local_meta.authors else None,
            isbn=local_meta.isbn or None,
            lang=prefs.language,
        )

        found = await _fetch_ebook_candidate(ol, gb, query, prefs.language)
        if found is None:
            continue
        fetched, provider_ids, art_url = found
        pids.update(provider_ids)
        _merge_ebook_metadata(fetched, local_meta, item.title)

        epub_path = resolve_within_root(item.rel_path, root)
        opf_path = epub_path.with_suffix(".opf")
        unknown = None
        if opf_path.is_file():
            try:
                unknown = read_opf_file(opf_path).unknown_elements
            except Exception:
                logger.warning(
                    "Failed to read existing OPF; unknown elements not preserved",
                    exc_info=True,
                )
                unknown = None

        write_opf(opf_path, fetched, unknown_elements=unknown)

        item.title = fetched.title
        item.year = fetched.year
        item.provider_ids_json = json.dumps(pids)
        item.metadata_json = fetched.model_dump_json()
        item.sidecar_mtime = opf_path.stat().st_mtime

        has_cover = False
        if art_url:
            cover_target = epub_path.with_suffix(".jpg")
            try:
                dl = await download_artwork(
                    http_client, art_url, cover_target, allow_redirects=True
                )
                await upsert_artwork(
                    session,
                    item_id=item.id,
                    art_type=ArtworkType.COVER.value,
                    rel_path=dl.path.relative_to(root).as_posix(),
                    source_url=art_url,
                    width=dl.width,
                    height=dl.height,
                )
                has_cover = True
            except ArtworkDownloadError as exc:
                logger.warning("Artwork download failed: %s", exc)

        item.state = ItemState.COMPLETE.value if has_cover else ItemState.MATCHED.value
        matched_count += 1

    await session.commit()
    return matched_count
