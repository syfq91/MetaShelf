"""Comic (.cbz) library scanner with embedded ComicInfo.xml and sidecar adoption."""

import asyncio
import logging
import re
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import (
    ArtworkType,
    ComicMetadata,
    ComicPageInfo,
    ComicPageType,
    ItemKind,
    ItemState,
)
from metashelf.readers.comicinfo_xml import read_cbz_embedded_comicinfo, read_comicinfo_file
from metashelf.scanner._common import ScanStats, is_unchanged, link_artwork_path, upsert_item
from metashelf.scanner.parser import parse_comic_filename
from metashelf.services.artwork_store import upsert_artwork
from metashelf.services.fs import collect_files, path_exists, path_is_dir, resolve_path
from metashelf.writers.comic_cover import extract_cbz_first_page_cover

logger = logging.getLogger(__name__)

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".avif", ".tif", ".tiff"}
_DIGITS_RE = re.compile(r"(\d+)")


def _natural_sort_key(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in _DIGITS_RE.split(name)]


def _archive_pages(cbz_path: Path) -> tuple[int, list[ComicPageInfo]]:
    """Derive page count and per-page info from the CBZ image listing.

    Pure sync helper (run via ``asyncio.to_thread``): first image page is
    the FrontCover, others default to Story. Dimensions are read with
    Pillow; unreadable pages keep ``None`` dimensions.
    """
    pages: list[ComicPageInfo] = []
    with zipfile.ZipFile(cbz_path, "r") as zf:
        infos = [
            info
            for info in zf.infolist()
            if not info.is_dir()
            and Path(info.filename).suffix.lower() in _IMAGE_SUFFIXES
            and "__MACOSX" not in info.filename
            and not Path(info.filename).name.startswith(".")
        ]
        infos.sort(key=lambda info: _natural_sort_key(info.filename))
        for idx, info in enumerate(infos):
            width: int | None = None
            height: int | None = None
            try:
                with Image.open(BytesIO(zf.read(info.filename))) as img:
                    width, height = img.size
            except Exception:  # noqa: BLE001 - unreadable page keeps unknown dimensions
                logger.debug("Could not read dimensions for %s page %s", cbz_path, info.filename)
            pages.append(
                ComicPageInfo(
                    image=idx,
                    types=[ComicPageType.FRONT_COVER] if idx == 0 else [ComicPageType.STORY],
                    image_size=info.file_size,
                    image_width=width,
                    image_height=height,
                )
            )
    return len(pages), pages


async def _load_comic_metadata(
    cbz_path: Path,
    sidecar_xml: Path,
    parsed: Any,
    rel_path: str,
) -> tuple[ComicMetadata, str]:
    meta = ComicMetadata(
        title=cbz_path.stem,
        series=parsed.series,
        number=parsed.number,
        volume=parsed.volume,
        year=parsed.year,
        format=parsed.format,
    )
    state = ItemState.UNMATCHED.value
    if await asyncio.to_thread(sidecar_xml.is_file):
        try:
            meta = (await asyncio.to_thread(read_comicinfo_file, sidecar_xml)).metadata
            if not meta.series:
                meta.series = parsed.series
            if not meta.number:
                meta.number = parsed.number
            if meta.summary or meta.publisher or meta.writers:
                state = ItemState.MATCHED.value
        except Exception:
            logger.warning("Failed to parse existing comic sidecar", exc_info=True)
            state = ItemState.ERROR.value
    else:
        try:
            embedded = await asyncio.to_thread(read_cbz_embedded_comicinfo, cbz_path)
            if embedded is not None:
                meta = embedded.metadata
                if not meta.series:
                    meta.series = parsed.series
                if not meta.number:
                    meta.number = parsed.number
        except Exception:
            logger.warning("Failed to parse existing comic sidecar", exc_info=True)

    try:
        archive_count, archive_pages = await asyncio.to_thread(_archive_pages, cbz_path)
    except Exception:
        logger.warning("Failed to list CBZ pages for %s", rel_path, exc_info=True)
        archive_count, archive_pages = 0, []
    if archive_count:
        if meta.page_count is None:
            meta.page_count = archive_count
        if not meta.pages:
            meta.pages = archive_pages
    return meta, state


def _find_sidecar_cover(cbz_path: Path, cover_path: Path) -> Path | None:
    """Return an existing sidecar cover (``<name>.jpg`` or ``<name>-poster.*``), or None."""
    candidates = (
        cover_path,
        cbz_path.with_name(f"{cbz_path.stem}-poster.jpg"),
        cbz_path.with_name(f"{cbz_path.stem}-poster.jpeg"),
        cbz_path.with_name(f"{cbz_path.stem}-poster.png"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


async def _ensure_comic_cover(
    session: AsyncSession,
    item: Item,
    root: Path,
    cbz_path: Path,
    cover_path: Path,
    sidecar_xml: Path,
) -> bool:
    """Link a sidecar cover or extract the CBZ's first image page as cover."""
    existing_cover = await asyncio.to_thread(_find_sidecar_cover, cbz_path, cover_path)
    if existing_cover is not None:
        await link_artwork_path(
            session,
            item.id,
            ArtworkType.COVER.value,
            existing_cover.relative_to(root).as_posix(),
        )
    else:
        cover = await asyncio.to_thread(extract_cbz_first_page_cover, cbz_path, cover_path)
        if cover is None:
            return False
        await upsert_artwork(
            session,
            item_id=item.id,
            art_type=ArtworkType.COVER.value,
            rel_path=cover.path.relative_to(root).as_posix(),
            source_url=None,
            width=cover.width,
            height=cover.height,
        )
    if await asyncio.to_thread(sidecar_xml.is_file) and item.state == ItemState.MATCHED.value:
        item.state = ItemState.COMPLETE.value
    return True


async def scan_comic_library(session: AsyncSession, library: Library) -> ScanStats:
    """Scan a comic library root for .cbz files incrementally."""
    root = await resolve_path(library.root_path)
    stats = ScanStats()
    if not await path_exists(root) or not await path_is_dir(root):
        return stats

    existing_rows = (
        (await session.execute(select(Item).where(Item.library_id == library.id))).scalars().all()
    )
    by_rel_path: dict[str, Item] = {item.rel_path: item for item in existing_rows}
    cover_item_ids = (
        set(
            (
                await session.execute(
                    select(Artwork.item_id).where(
                        Artwork.type == ArtworkType.COVER.value,
                        Artwork.item_id.in_([item.id for item in existing_rows]),
                    )
                )
            )
            .scalars()
            .all()
        )
        if existing_rows
        else set()
    )

    cbz_files = await collect_files(
        root,
        lambda p: p.suffix.lower() == ".cbz" and not p.name.startswith("."),
    )

    for cbz_path in cbz_files:
        rel_path = cbz_path.relative_to(root).as_posix()
        stat = cbz_path.stat()
        sidecar_xml = cbz_path.with_suffix(".xml")
        xml_mtime = sidecar_xml.stat().st_mtime if sidecar_xml.is_file() else None

        existing = by_rel_path.get(rel_path)
        if is_unchanged(
            existing,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
            sidecar_mtime=xml_mtime,
        ):
            stats.skipped += 1
            if existing is not None and existing.id not in cover_item_ids:
                await _ensure_comic_cover(
                    session,
                    existing,
                    root,
                    cbz_path,
                    cbz_path.with_suffix(".jpg"),
                    sidecar_xml,
                )
                cover_item_ids.add(existing.id)
            continue

        parsed = parse_comic_filename(rel_path)
        meta, state = await _load_comic_metadata(cbz_path, sidecar_xml, parsed, rel_path)
        item, added = await upsert_item(
            session,
            library_id=library.id,
            kind=ItemKind.COMIC.value,
            rel_path=rel_path,
            existing=existing,
            title=meta.title or f"{meta.series} #{meta.number}".strip(),
            year=meta.year,
            state=state,
            provider_ids_json="{}",
            metadata_json=meta.model_dump_json(),
            sidecar_mtime=xml_mtime,
            media_mtime=stat.st_mtime,
            media_size=stat.st_size,
        )
        if added:
            stats.added += 1
        else:
            stats.updated += 1

        await _ensure_comic_cover(
            session, item, root, cbz_path, cbz_path.with_suffix(".jpg"), sidecar_xml
        )
        cover_item_ids.add(item.id)

    await session.commit()
    return stats
