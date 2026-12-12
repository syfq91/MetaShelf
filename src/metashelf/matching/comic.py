"""Comic series-to-volume and issue auto-matching via Comic Vine."""

import asyncio
import json
import logging
import re
from datetime import date
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import ArtworkType, ComicMetadata, ItemKind, ItemState
from metashelf.matching.cover_hash import covers_look_same
from metashelf.providers.base import Candidate, SearchQuery
from metashelf.providers.comicvine import ComicVineProvider, VolumeIssueSummary
from metashelf.readers.comicinfo_xml import read_comicinfo_file
from metashelf.services.fs import resolve_path
from metashelf.services.paths import resolve_within_root
from metashelf.writers.artwork import (
    ArtworkDownloadError,
    DownloadedArtwork,
    download_artwork,
    download_bytes_capped,
)
from metashelf.writers.comic_cover import extract_cbz_first_page_cover, read_cbz_first_page_bytes
from metashelf.writers.comicinfo_xml import write_comicinfo_xml

logger = logging.getLogger(__name__)


def _normalize_issue_key(raw: str) -> str:
    s = raw.strip().lstrip("#")
    if s.isdigit():
        return str(int(s))
    return s.lower()


def _pick_volume(candidates: list[Candidate], probe: ComicMetadata) -> Candidate:
    """Pick the best Comic Vine volume for a series group using local hints.

    Publisher and format matches score positively; a start year far from
    the local year penalizes slightly. Ties keep Comic Vine's ranking.
    """

    def score(cand: Candidate) -> float:
        value = 0.0
        if probe.publisher and cand.extra.get("publisher", "").lower() == probe.publisher.lower():
            value += 3.0
        if probe.format and cand.extra.get("format", "").lower() == probe.format.lower():
            value += 2.0
        if probe.year and cand.year:
            value -= min(abs(probe.year - cand.year), 10) / 10.0
        return value

    return max(candidates, key=score)


_COVER_DATE_RE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")


def _rank_issue_candidates(
    candidates: list[VolumeIssueSummary],
    local_meta: ComicMetadata,
) -> list[VolumeIssueSummary]:
    """Rank same-numbered issues by cover-date proximity to the local date."""

    def key(iss: VolumeIssueSummary) -> int:
        m = _COVER_DATE_RE.search(iss.cover_date or "")
        if not m:
            return 10**9
        cand_date = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if local_meta.year and local_meta.month:
            local_date = date(local_meta.year, local_meta.month, local_meta.day or 1)
            return abs((cand_date - local_date).days)
        if local_meta.year:
            return abs(cand_date.year - local_meta.year) * 365
        return 10**9

    return sorted(candidates, key=key)


async def _cover_verifies(
    http_client: httpx.AsyncClient,
    cv: ComicVineProvider,
    issue_id: str,
    local_bytes: bytes | None,
) -> bool:
    """Verify the local first page looks like the candidate's Comic Vine cover.

    Returns True when verification is unavailable (no local page, no
    provider cover, undecodable image) so matching still proceeds;
    False only on a positive mismatch.
    """
    if not local_bytes:
        return True
    arts = await cv.artwork("comic", issue_id)
    if not arts:
        return True
    try:
        remote_bytes = await download_bytes_capped(http_client, arts[0].url, allow_redirects=True)
    except Exception:
        logger.warning("Could not download Comic Vine cover for verification", exc_info=True)
        return True
    return covers_look_same(local_bytes, remote_bytes) is not False


async def auto_match_comic_library(
    session: AsyncSession,
    library: Library,
    cv: ComicVineProvider,
    http_client: httpx.AsyncClient,
    cover_source: str = "provider",
) -> int:
    """Auto-match unmatched CBZ comics by series volume and issue number."""
    root = await resolve_path(library.root_path)
    items = (
        (
            await session.execute(
                select(Item)
                .where(
                    Item.library_id == library.id,
                    Item.kind == ItemKind.COMIC.value,
                    Item.state == ItemState.UNMATCHED.value,
                )
                .order_by(Item.rel_path)
            )
        )
        .scalars()
        .all()
    )

    # Group items by series to avoid redundant volume searches
    by_series: dict[str, list[Item]] = {}
    for item in items:
        pids: dict[str, str] = json.loads(item.provider_ids_json or "{}")
        if pids or item.state == ItemState.DIRTY.value:
            continue
        meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
        key = meta.series or Path(item.rel_path).parts[0]
        by_series.setdefault(key, []).append(item)

    matched_count = 0
    for series_name, series_items in by_series.items():
        vols = await cv.search("comic", SearchQuery(title=series_name))
        if not vols:
            continue
        probe = ComicMetadata.model_validate_json(series_items[0].metadata_json or "{}")
        best_vol = _pick_volume(vols, probe)
        publisher = best_vol.extra.get("publisher", "")
        issues = await cv.list_volume_issues(best_vol.provider_id)
        by_num: dict[str, list[VolumeIssueSummary]] = {}
        for iss in issues:
            if iss.number:
                by_num.setdefault(_normalize_issue_key(iss.number), []).append(iss)

        for item in series_items:
            local_meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
            candidates = _rank_issue_candidates(
                by_num.get(_normalize_issue_key(local_meta.number), []), local_meta
            )[:3]
            if not candidates:
                continue

            cbz_path = resolve_within_root(item.rel_path, root)
            local_cover = await asyncio.to_thread(read_cbz_first_page_bytes, cbz_path)

            fetched: ComicMetadata | None = None
            iss_summary: VolumeIssueSummary | None = None
            for cand in candidates:
                cand_meta = await cv.fetch("comic", cand.issue_id, "en")
                assert isinstance(cand_meta, ComicMetadata)
                if not await _cover_verifies(http_client, cv, cand.issue_id, local_cover):
                    logger.warning(
                        "Cover mismatch for %s; rejecting Comic Vine issue %s",
                        item.rel_path,
                        cand.issue_id,
                    )
                    continue
                fetched, iss_summary = cand_meta, cand
                break
            if fetched is None or iss_summary is None:
                continue

            if not fetched.publisher and publisher:
                fetched.publisher = publisher
            if fetched.volume is None and local_meta.volume is not None:
                fetched.volume = local_meta.volume
            xml_path = cbz_path.with_suffix(".xml")
            unknown = None
            if xml_path.is_file():
                try:
                    unknown = read_comicinfo_file(xml_path).unknown_elements
                except Exception:
                    logger.warning(
                        "Failed to read existing ComicInfo.xml",
                        exc_info=True,
                    )
                    unknown = None

            write_comicinfo_xml(xml_path, fetched, unknown_elements=unknown)

            item.title = fetched.title or f"{fetched.series} #{fetched.number}".strip()
            item.year = fetched.year
            item.provider_ids_json = json.dumps(
                {
                    "comicvine_volume": best_vol.provider_id,
                    "comicvine_issue": iss_summary.issue_id,
                }
            )
            item.metadata_json = fetched.model_dump_json()
            item.sidecar_mtime = xml_path.stat().st_mtime

            cover_target = cbz_path.with_suffix(".jpg")
            dl: DownloadedArtwork | None = None
            source_url: str | None = None
            if cover_source == "archive":
                dl = extract_cbz_first_page_cover(cbz_path, cover_target)
            else:
                arts = await cv.artwork("comic", iss_summary.issue_id)
                if arts:
                    try:
                        dl = await download_artwork(http_client, arts[0].url, cover_target)
                        source_url = arts[0].url
                    except ArtworkDownloadError:
                        dl = None
                if dl is None:
                    dl = extract_cbz_first_page_cover(cbz_path, cover_target)

            if dl is not None:
                rel_cover = dl.path.relative_to(root).as_posix()
                existing_art = (
                    await session.execute(
                        select(Artwork).where(
                            Artwork.item_id == item.id,
                            Artwork.type == ArtworkType.COVER.value,
                        )
                    )
                ).scalar_one_or_none()
                if existing_art is None:
                    session.add(
                        Artwork(
                            item_id=item.id,
                            type=ArtworkType.COVER.value,
                            rel_path=rel_cover,
                            source_url=source_url,
                            width=dl.width,
                            height=dl.height,
                        )
                    )
                else:
                    existing_art.rel_path = rel_cover
                    existing_art.source_url = source_url
                    existing_art.width = dl.width
                    existing_art.height = dl.height

            item.state = ItemState.COMPLETE.value if dl is not None else ItemState.MATCHED.value
            matched_count += 1

    await session.commit()
    return matched_count
