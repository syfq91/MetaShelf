"""Comics library view (series-grouped list), detail editor, and ComicInfo.xml saving."""

import json
import logging
from typing import Annotated, cast

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import func, select

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import ArtworkType, ComicMetadata, ItemKind, ItemState, Manga
from metashelf.providers.base import ProviderError, SearchQuery
from metashelf.readers.comicinfo_xml import read_comicinfo_file
from metashelf.services.fs import resolve_path
from metashelf.services.googlebooks_scrape import (
    get_google_books_provider,
    save_googlebooks_cover,
)
from metashelf.services.paths import resolve_within_root
from metashelf.web.deps import DbSession
from metashelf.web.routers._common import (
    BulkFieldSpec,
    attach_items_updated_header,
    build_bulk_fields,
    detail_context,
    group_by_folder,
    load_folder_items,
    resolve_bulk_updates,
    serve_artwork,
)
from metashelf.web.routers._common import split_csv as _split_csv
from metashelf.web.templating import get_nav_context, render_template
from metashelf.writers.comicinfo_xml import write_comicinfo_xml

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/comics", tags=["comics"])

PAGE_SIZE = 50

MANGA_CHOICES: tuple[tuple[str, str], ...] = (
    (Manga.UNKNOWN.value, "Unknown"),
    (Manga.NO.value, "No (Left to Right)"),
    (Manga.YES.value, "Yes (Manga)"),
    (Manga.YES_AND_RIGHT_TO_LEFT.value, "Yes & Right to Left"),
)


def _parse_manga(raw: str) -> Manga:
    try:
        return Manga(raw.strip())
    except ValueError:
        return Manga.UNKNOWN


COMIC_BULK_FIELDS: tuple[BulkFieldSpec, ...] = (
    BulkFieldSpec("series", "Series"),
    BulkFieldSpec("title", "Title"),
    BulkFieldSpec("number", "Number"),
    BulkFieldSpec("volume", "Volume", kind="int"),
    BulkFieldSpec("year", "Year", kind="int"),
    BulkFieldSpec("month", "Month", kind="int"),
    BulkFieldSpec("day", "Day", kind="int"),
    BulkFieldSpec("count", "Count", kind="int"),
    BulkFieldSpec("publisher", "Publisher"),
    BulkFieldSpec("imprint", "Imprint"),
    BulkFieldSpec("writers", "Writers (comma-separated)", kind="csv"),
    BulkFieldSpec("artists", "Artists (comma-separated)", kind="csv"),
    BulkFieldSpec("characters", "Characters (comma-separated)", kind="csv"),
    BulkFieldSpec("teams", "Teams (comma-separated)", kind="csv"),
    BulkFieldSpec("locations", "Locations (comma-separated)", kind="csv"),
    BulkFieldSpec("story_arc", "Story Arc"),
    BulkFieldSpec("series_group", "Series Group"),
    BulkFieldSpec("language_iso", "Language (ISO)"),
    BulkFieldSpec("format", "Format"),
    BulkFieldSpec("manga", "Manga / Reading Direction", kind="select", choices=MANGA_CHOICES),
    BulkFieldSpec("summary", "Summary", kind="textarea", wide=True),
    BulkFieldSpec("notes", "Notes", kind="textarea", wide=True),
)


def _comic_row_update(item: Item, meta: ComicMetadata | None = None) -> dict[str, object]:
    resolved = meta or ComicMetadata.model_validate_json(item.metadata_json or "{}")
    return {
        "id": item.id,
        "title": resolved.title or item.title,
        "number": f"#{resolved.number or '?'}",
        "state": item.state,
    }


def _comic_bulk_context(
    request: Request,
    folder_name: str,
    items: list[Item],
    toast: str | None = None,
) -> dict[str, object]:
    base = request.app.state.settings.base_url.rstrip("/")
    return {
        "folder_name": folder_name,
        "items": items,
        "dirty_count": sum(1 for it in items if it.state == ItemState.DIRTY.value),
        "fields": build_bulk_fields(items, ComicMetadata, COMIC_BULK_FIELDS),
        "item_unit_singular": "issue",
        "item_unit_plural": "issues",
        "edit_url": f"{base}/comics/bulk/edit",
        "save_url": f"{base}/comics/bulk/save",
        "save_button_label": "Save All ComicInfo XML",
        "item_url_prefix": f"{base}/comics",
        "target_pane": "#comic-detail-pane",
        "toast": toast,
    }


@router.get("", response_class=HTMLResponse)
async def comics_index(
    request: Request,
    session: DbSession,
    q: Annotated[str, Query()] = "",
    selected_id: Annotated[int | None, Query()] = None,
) -> HTMLResponse:
    """Render two-pane Comics library view grouped by series -> issue."""
    nav_ctx = await get_nav_context(session)
    stmt = select(Item).where(Item.kind == ItemKind.COMIC.value)
    if q.strip():
        stmt = stmt.where(Item.title.ilike(f"%{q.strip()}%"))
    items_total = int(
        (await session.scalar(select(func.count()).select_from(stmt.subquery()))) or 0
    )
    items = list(
        (await session.execute(stmt.order_by(Item.rel_path.asc()).limit(PAGE_SIZE))).scalars().all()
    )
    series_groups = group_by_folder(items, ComicMetadata)

    selected_item: Item | None = None
    if selected_id is not None:
        selected_item = await session.get(Item, selected_id)
    elif items:
        selected_item = items[0]

    detail_ctx = (
        await detail_context(session, selected_item, ComicMetadata) if selected_item else {}
    )
    return render_template(
        request,
        "comics/index.html",
        {
            "active_nav": "comics",
            "q": q,
            "items_total": items_total,
            "page": 1,
            "has_more": len(items) == PAGE_SIZE,
            "series_groups": series_groups,
            "selected_item": selected_item,
            **nav_ctx,
            **detail_ctx,
        },
    )


@router.get("/list", response_class=HTMLResponse)
async def comics_list_fragment(
    request: Request,
    session: DbSession,
    q: Annotated[str, Query()] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    selected_id: Annotated[int | None, Query()] = None,
) -> HTMLResponse:
    """Return HTMX fragment with the next page of items (infinite scroll)."""
    stmt = select(Item).where(Item.kind == ItemKind.COMIC.value)
    if q.strip():
        stmt = stmt.where(Item.title.ilike(f"%{q.strip()}%"))
    items = list(
        (
            await session.execute(
                stmt.order_by(Item.rel_path.asc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
            )
        )
        .scalars()
        .all()
    )
    series_groups = group_by_folder(items, ComicMetadata)
    selected_item = await session.get(Item, selected_id) if selected_id is not None else None
    detail_ctx = (
        await detail_context(session, selected_item, ComicMetadata) if selected_item else {}
    )
    return render_template(
        request,
        "comics/_list.html",
        {
            "q": q,
            "items": items,
            "series_groups": series_groups,
            "page": page,
            "has_more": len(items) == PAGE_SIZE,
            "selected_item": selected_item,
            **detail_ctx,
        },
    )


@router.get("/bulk", response_class=HTMLResponse)
async def comic_bulk_form(
    request: Request,
    session: DbSession,
    folder: Annotated[str, Query()],
) -> HTMLResponse:
    """Render bulk edit form for all comics in a top-level folder."""
    items = await load_folder_items(session, ItemKind.COMIC.value, folder, order_by_rel_path=True)
    if not items:
        raise HTTPException(status_code=404, detail="Comic folder not found")
    return render_template(
        request,
        "partials/_bulk_edit.html",
        _comic_bulk_context(request, folder, items),
    )


@router.post("/bulk/edit", response_class=HTMLResponse)
async def comic_bulk_edit(
    request: Request,
    session: DbSession,
) -> HTMLResponse:
    """Apply non-``*varies*`` field edits across all comics in a folder."""
    form = await request.form()
    folder = str(form.get("folder") or "")
    items = await load_folder_items(session, ItemKind.COMIC.value, folder, order_by_rel_path=True)
    if not items:
        raise HTTPException(status_code=404, detail="Comic folder not found")

    updates = resolve_bulk_updates(form, COMIC_BULK_FIELDS)
    updated_count = 0
    for item in items:
        meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
        changed = False
        for field_name, new_val in updates.items():
            if field_name == "manga" and isinstance(new_val, str):
                new_val = _parse_manga(new_val)
            if getattr(meta, field_name) != new_val:
                setattr(meta, field_name, new_val)
                if field_name == "artists":
                    meta.pencillers = new_val
                changed = True
        if changed:
            item.title = meta.title or f"{meta.series} #{meta.number}".strip()
            item.year = meta.year
            item.metadata_json = meta.model_dump_json()
            item.state = ItemState.DIRTY.value
            updated_count += 1
    if updated_count:
        await session.commit()

    toast = (
        f"Staged changes on {updated_count} of {len(items)} comics (dirty)."
        if updated_count
        else "No changes to apply."
    )
    resp = render_template(
        request,
        "partials/_bulk_edit.html",
        _comic_bulk_context(request, folder, items, toast=toast),
    )
    return attach_items_updated_header(resp, [_comic_row_update(it) for it in items])


@router.post("/bulk/save", response_class=HTMLResponse)
async def comic_bulk_save(
    request: Request,
    session: DbSession,
    folder: Annotated[str, Form()],
) -> HTMLResponse:
    """Write ComicInfo XML sidecars for all comics in a folder."""
    items = await load_folder_items(session, ItemKind.COMIC.value, folder, order_by_rel_path=True)
    if not items:
        raise HTTPException(status_code=404, detail="Comic folder not found")

    libs: dict[int, Library] = {}
    cover_ids = set(
        (
            await session.execute(
                select(Artwork.item_id).where(
                    Artwork.type == ArtworkType.COVER.value,
                    Artwork.item_id.in_([it.id for it in items]),
                )
            )
        )
        .scalars()
        .all()
    )
    saved_count = 0
    for item in items:
        library = libs.get(item.library_id)
        if library is None:
            library = await session.get(Library, item.library_id)
            if library is None:
                continue
            libs[item.library_id] = library
        root = await resolve_path(library.root_path)
        cbz_path = resolve_within_root(item.rel_path, root)
        xml_path = cbz_path.with_suffix(".xml")
        unknown = None
        if xml_path.is_file():
            try:
                unknown = read_comicinfo_file(xml_path).unknown_elements
            except Exception:
                logger.warning("Failed to read existing ComicInfo.xml", exc_info=True)
                unknown = None
        meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
        write_comicinfo_xml(xml_path, meta, unknown_elements=unknown)
        item.sidecar_mtime = xml_path.stat().st_mtime
        item.state = ItemState.COMPLETE.value if item.id in cover_ids else ItemState.MATCHED.value
        saved_count += 1
    await session.commit()

    resp = render_template(
        request,
        "partials/_bulk_edit.html",
        _comic_bulk_context(
            request,
            folder,
            items,
            toast=f"Saved {saved_count} ComicInfo XML sidecars to disk.",
        ),
    )
    return attach_items_updated_header(resp, [_comic_row_update(it) for it in items])


@router.get("/{item_id}", response_class=HTMLResponse)
async def comic_detail_fragment(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")
    ctx = await detail_context(session, item, ComicMetadata)
    return render_template(request, "comics/_detail.html", ctx)


@router.post(
    "/{item_id}/edit",
    response_class=HTMLResponse,
)
async def comic_edit(
    request: Request,
    session: DbSession,
    item_id: int,
    title: Annotated[str, Form()] = "",
    series: Annotated[str, Form()] = "",
    number: Annotated[str, Form()] = "",
    volume: Annotated[str, Form()] = "",
    year: Annotated[str, Form()] = "",
    month: Annotated[str, Form()] = "",
    day: Annotated[str, Form()] = "",
    count: Annotated[str, Form()] = "",
    publisher: Annotated[str, Form()] = "",
    imprint: Annotated[str, Form()] = "",
    writers: Annotated[str, Form()] = "",
    artists: Annotated[str, Form()] = "",
    characters: Annotated[str, Form()] = "",
    teams: Annotated[str, Form()] = "",
    locations: Annotated[str, Form()] = "",
    story_arc: Annotated[str, Form()] = "",
    series_group: Annotated[str, Form()] = "",
    language_iso: Annotated[str, Form()] = "",
    comic_format: Annotated[str, Form(alias="format")] = "",
    manga: Annotated[str, Form()] = Manga.UNKNOWN.value,
    summary: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")

    meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
    meta.title = title.strip()
    meta.series = series.strip()
    meta.number = number.strip()
    meta.volume = int(volume.strip()) if volume.strip().isdigit() else None
    meta.year = int(year.strip()) if year.strip().isdigit() else None
    meta.month = int(month.strip()) if month.strip().isdigit() else None
    meta.day = int(day.strip()) if day.strip().isdigit() else None
    meta.count = int(count.strip()) if count.strip().isdigit() else None
    meta.publisher = publisher.strip()
    meta.imprint = imprint.strip()
    meta.writers = _split_csv(writers)
    meta.artists = _split_csv(artists)
    meta.pencillers = meta.artists
    meta.characters = _split_csv(characters)
    meta.teams = _split_csv(teams)
    meta.locations = _split_csv(locations)
    meta.story_arc = story_arc.strip()
    meta.series_group = series_group.strip()
    meta.language_iso = language_iso.strip()
    meta.format = comic_format.strip()
    meta.manga = _parse_manga(manga)
    meta.summary = summary.strip()
    meta.notes = notes.strip()

    item.title = meta.title or f"{meta.series} #{meta.number}".strip()
    item.year = meta.year
    item.metadata_json = meta.model_dump_json()
    item.state = ItemState.DIRTY.value
    await session.commit()

    ctx = await detail_context(session, item, ComicMetadata, toast="Changes staged (dirty).")
    resp = render_template(request, "comics/_detail.html", ctx)
    return attach_items_updated_header(resp, [_comic_row_update(item, meta)])


@router.post(
    "/{item_id}/save",
    response_class=HTMLResponse,
)
async def comic_save(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")
    library = await session.get(Library, item.library_id)
    if library is None:
        raise HTTPException(status_code=404, detail="Library not found")

    root = await resolve_path(library.root_path)
    cbz_path = resolve_within_root(item.rel_path, root)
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

    meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
    write_comicinfo_xml(xml_path, meta, unknown_elements=unknown)
    item.sidecar_mtime = xml_path.stat().st_mtime
    has_cover = (
        await session.execute(
            select(Artwork).where(
                Artwork.item_id == item.id,
                Artwork.type == ArtworkType.COVER.value,
            )
        )
    ).scalar_one_or_none() is not None
    item.state = ItemState.COMPLETE.value if has_cover else ItemState.MATCHED.value
    await session.commit()

    ctx = await detail_context(
        session, item, ComicMetadata, toast="Saved ComicInfo XML sidecar to disk."
    )
    resp = render_template(request, "comics/_detail.html", ctx)
    return attach_items_updated_header(resp, [_comic_row_update(item, meta)])


@router.get("/{item_id}/scrape", response_class=HTMLResponse)
async def comic_scrape_modal(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    """Open Google Books search modal prefilled from comic metadata."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")
    meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
    base = request.app.state.settings.base_url.rstrip("/")
    query_title = meta.series or meta.title or item.title
    if meta.volume is not None:
        query_title = f"{query_title} {meta.volume}".strip()
    query_author = meta.writers[0] if meta.writers else ""
    candidates = None
    error: str | None = None
    if query_title.strip():
        provider = await get_google_books_provider(request, session)
        try:
            candidates = await provider.search(
                "comic",
                SearchQuery(title=query_title.strip(), author=query_author.strip()),
            )
            await session.commit()
        except ProviderError as exc:
            candidates = []
            error = str(exc)
    return render_template(
        request,
        "partials/_googlebooks_modal.html",
        {
            "modal_title": "Search Google Books (Comic)",
            "search_url": f"{base}/comics/{item.id}/scrape/search",
            "apply_url": f"{base}/comics/{item.id}/scrape/apply",
            "target_pane": "#comic-detail-pane",
            "show_isbn": False,
            "query_title": query_title,
            "query_author": query_author,
            "query_isbn": "",
            "candidates": candidates,
            "error": error,
        },
    )


@router.post(
    "/{item_id}/scrape/search",
    response_class=HTMLResponse,
)
async def comic_scrape_search(
    request: Request,
    session: DbSession,
    item_id: int,
    title: Annotated[str, Form()],
    author: Annotated[str, Form()] = "",
) -> HTMLResponse:
    """Search Google Books for comic candidates."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")

    provider = await get_google_books_provider(request, session)
    candidates = []
    error: str | None = None
    try:
        candidates = await provider.search(
            "comic",
            SearchQuery(title=title.strip(), author=author.strip()),
        )
        await session.commit()
    except ProviderError as exc:
        error = str(exc)

    base = request.app.state.settings.base_url.rstrip("/")
    return render_template(
        request,
        "partials/_googlebooks_modal.html",
        {
            "modal_title": "Search Google Books (Comic)",
            "search_url": f"{base}/comics/{item.id}/scrape/search",
            "apply_url": f"{base}/comics/{item.id}/scrape/apply",
            "target_pane": "#comic-detail-pane",
            "show_isbn": False,
            "query_title": title.strip(),
            "query_author": author.strip(),
            "query_isbn": "",
            "candidates": candidates,
            "error": error,
        },
    )


@router.post(
    "/{item_id}/scrape/apply",
    response_class=HTMLResponse,
)
async def comic_scrape_apply(
    request: Request,
    session: DbSession,
    item_id: int,
    provider_id: Annotated[str, Form()],
) -> HTMLResponse:
    """Fetch comic metadata and cover from Google Books and stage on item."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.COMIC.value:
        raise HTTPException(status_code=404, detail="Comic not found")
    library = await session.get(Library, item.library_id)
    if library is None:
        raise HTTPException(status_code=404, detail="Library not found")

    local_meta = ComicMetadata.model_validate_json(item.metadata_json or "{}")
    provider = await get_google_books_provider(request, session)
    fetched = cast(ComicMetadata, await provider.fetch("comic", provider_id))

    if not fetched.number and local_meta.number:
        fetched.number = local_meta.number
    if fetched.volume is None and local_meta.volume is not None:
        fetched.volume = local_meta.volume
    if not fetched.artists and local_meta.artists:
        fetched.artists = local_meta.artists
    if not fetched.title:
        fetched.title = local_meta.title or item.title

    root = await resolve_path(library.root_path)
    cbz_path = resolve_within_root(item.rel_path, root)
    cover_path = cbz_path.with_suffix(".jpg")
    await save_googlebooks_cover(
        session,
        request.app.state.http_client,
        provider,
        item,
        "comic",
        provider_id,
        cover_path,
        root,
    )

    pids: dict[str, str] = json.loads(item.provider_ids_json or "{}")
    pids["googlebooks"] = provider_id
    item.title = fetched.title
    item.year = fetched.year
    item.provider_ids_json = json.dumps(pids)
    item.metadata_json = fetched.model_dump_json()
    item.state = ItemState.DIRTY.value
    await session.commit()

    ctx = await detail_context(
        session,
        item,
        ComicMetadata,
        toast="Applied Google Books metadata. Click Save ComicInfo XML to write.",
    )
    resp = render_template(request, "comics/_detail.html", ctx)
    return attach_items_updated_header(resp, [_comic_row_update(item, fetched)])


@router.get("/{item_id}/artwork/{art_type}")
async def serve_comic_artwork(
    session: DbSession,
    item_id: int,
    art_type: str,
) -> FileResponse:
    return await serve_artwork(session, item_id, art_type)
