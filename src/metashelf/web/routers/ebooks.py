"""Ebooks library view, detail editor (series, multiple authors, ISBN), and OPF saving."""

import json
import logging
from typing import Annotated, cast

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import func, select

from metashelf.db.models import Artwork, Item, Library
from metashelf.domain.models import ArtworkType, EbookMetadata, ItemKind, ItemState
from metashelf.providers.base import ProviderError, SearchQuery
from metashelf.readers.opf_ebook import read_opf_file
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
from metashelf.writers.opf_ebook import write_opf

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ebooks", tags=["ebooks"])

PAGE_SIZE = 50

EBOOK_BULK_FIELDS: tuple[BulkFieldSpec, ...] = (
    BulkFieldSpec("title", "Title"),
    BulkFieldSpec("authors", "Authors (comma-separated)", kind="csv"),
    BulkFieldSpec("series", "Series"),
    BulkFieldSpec("series_index", "Series Index"),
    BulkFieldSpec("isbn", "ISBN"),
    BulkFieldSpec("publisher", "Publisher"),
    BulkFieldSpec("published_date", "Published Date"),
    BulkFieldSpec("subjects", "Subjects / Tags (comma-separated)", kind="csv", wide=True),
    BulkFieldSpec("description", "Description", kind="textarea", wide=True),
)


def _ebook_row_update(item: Item, meta: EbookMetadata | None = None) -> dict[str, object]:
    resolved = meta or EbookMetadata.model_validate_json(item.metadata_json or "{}")
    payload: dict[str, object] = {
        "id": item.id,
        "title": resolved.title or item.title,
        "state": item.state,
    }
    if resolved.series_index:
        payload["number"] = f"#{resolved.series_index}"
    return payload


def _ebook_bulk_context(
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
        "fields": build_bulk_fields(items, EbookMetadata, EBOOK_BULK_FIELDS),
        "item_unit_singular": "book",
        "item_unit_plural": "books",
        "edit_url": f"{base}/ebooks/bulk/edit",
        "save_url": f"{base}/ebooks/bulk/save",
        "save_button_label": "Save All .opf",
        "item_url_prefix": f"{base}/ebooks",
        "target_pane": "#ebook-detail-pane",
        "toast": toast,
    }


@router.get("", response_class=HTMLResponse)
async def ebooks_index(
    request: Request,
    session: DbSession,
    q: Annotated[str, Query()] = "",
    selected_id: Annotated[int | None, Query()] = None,
) -> HTMLResponse:
    """Render Ebooks library view grouped by series/author."""
    nav_ctx = await get_nav_context(session)
    stmt = select(Item).where(Item.kind == ItemKind.EBOOK.value)
    if q.strip():
        stmt = stmt.where(Item.title.ilike(f"%{q.strip()}%"))
    items_total = int(
        (await session.scalar(select(func.count()).select_from(stmt.subquery()))) or 0
    )
    items = list(
        (await session.execute(stmt.order_by(Item.title.asc()).limit(PAGE_SIZE))).scalars().all()
    )
    ebook_groups = group_by_folder(items, EbookMetadata)

    selected_item: Item | None = None
    if selected_id is not None:
        selected_item = await session.get(Item, selected_id)
    elif items:
        selected_item = items[0]

    detail_ctx = (
        await detail_context(session, selected_item, EbookMetadata) if selected_item else {}
    )
    return render_template(
        request,
        "ebooks/index.html",
        {
            "active_nav": "ebooks",
            "q": q,
            "items_total": items_total,
            "page": 1,
            "has_more": len(items) == PAGE_SIZE,
            "items": items,
            "ebook_groups": ebook_groups,
            "selected_item": selected_item,
            **nav_ctx,
            **detail_ctx,
        },
    )


@router.get("/list", response_class=HTMLResponse)
async def ebooks_list_fragment(
    request: Request,
    session: DbSession,
    q: Annotated[str, Query()] = "",
    page: Annotated[int, Query(ge=1)] = 1,
    selected_id: Annotated[int | None, Query()] = None,
) -> HTMLResponse:
    """Return HTMX fragment with the next page of items (infinite scroll)."""
    stmt = select(Item).where(Item.kind == ItemKind.EBOOK.value)
    if q.strip():
        stmt = stmt.where(Item.title.ilike(f"%{q.strip()}%"))
    items = list(
        (
            await session.execute(
                stmt.order_by(Item.title.asc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
            )
        )
        .scalars()
        .all()
    )
    ebook_groups = group_by_folder(items, EbookMetadata)
    selected_item = await session.get(Item, selected_id) if selected_id is not None else None
    detail_ctx = (
        await detail_context(session, selected_item, EbookMetadata) if selected_item else {}
    )
    return render_template(
        request,
        "ebooks/_list.html",
        {
            "q": q,
            "items": items,
            "ebook_groups": ebook_groups,
            "page": page,
            "has_more": len(items) == PAGE_SIZE,
            "selected_item": selected_item,
            **detail_ctx,
        },
    )


@router.get("/bulk", response_class=HTMLResponse)
async def ebook_bulk_form(
    request: Request,
    session: DbSession,
    folder: Annotated[str, Query()],
) -> HTMLResponse:
    """Render bulk edit form for all ebooks in a top-level folder."""
    items = await load_folder_items(session, ItemKind.EBOOK.value, folder)
    if not items:
        raise HTTPException(status_code=404, detail="Ebook folder not found")
    return render_template(
        request,
        "partials/_bulk_edit.html",
        _ebook_bulk_context(request, folder, items),
    )


@router.post("/bulk/edit", response_class=HTMLResponse)
async def ebook_bulk_edit(
    request: Request,
    session: DbSession,
) -> HTMLResponse:
    """Apply non-``*varies*`` field edits across all ebooks in a folder."""
    form = await request.form()
    folder = str(form.get("folder") or "")
    items = await load_folder_items(session, ItemKind.EBOOK.value, folder)
    if not items:
        raise HTTPException(status_code=404, detail="Ebook folder not found")

    updates = resolve_bulk_updates(form, EBOOK_BULK_FIELDS)
    updated_count = 0
    for item in items:
        meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
        changed = False
        for field_name, new_val in updates.items():
            if getattr(meta, field_name) != new_val:
                setattr(meta, field_name, new_val)
                if (
                    field_name == "published_date"
                    and isinstance(new_val, str)
                    and len(new_val) >= 4
                    and new_val[:4].isdigit()
                ):
                    meta.year = int(new_val[:4])
                changed = True
        if changed:
            item.title = meta.title or item.title
            item.year = meta.year
            item.metadata_json = meta.model_dump_json()
            item.state = ItemState.DIRTY.value
            updated_count += 1
    if updated_count:
        await session.commit()

    toast = (
        f"Staged changes on {updated_count} of {len(items)} ebooks (dirty)."
        if updated_count
        else "No changes to apply."
    )
    resp = render_template(
        request,
        "partials/_bulk_edit.html",
        _ebook_bulk_context(request, folder, items, toast=toast),
    )
    return attach_items_updated_header(resp, [_ebook_row_update(it) for it in items])


@router.post("/bulk/save", response_class=HTMLResponse)
async def ebook_bulk_save(
    request: Request,
    session: DbSession,
    folder: Annotated[str, Form()],
) -> HTMLResponse:
    """Write .opf sidecars for all ebooks in a folder."""
    items = await load_folder_items(session, ItemKind.EBOOK.value, folder)
    if not items:
        raise HTTPException(status_code=404, detail="Ebook folder not found")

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
        meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
        write_opf(opf_path, meta, unknown_elements=unknown)
        item.sidecar_mtime = opf_path.stat().st_mtime
        item.state = ItemState.COMPLETE.value if item.id in cover_ids else ItemState.MATCHED.value
        saved_count += 1
    await session.commit()

    resp = render_template(
        request,
        "partials/_bulk_edit.html",
        _ebook_bulk_context(
            request,
            folder,
            items,
            toast=f"Saved {saved_count} .opf sidecars to disk.",
        ),
    )
    return attach_items_updated_header(resp, [_ebook_row_update(it) for it in items])


@router.get("/{item_id}", response_class=HTMLResponse)
async def ebook_detail_fragment(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")
    ctx = await detail_context(session, item, EbookMetadata)
    return render_template(request, "ebooks/_detail.html", ctx)


@router.post(
    "/{item_id}/edit",
    response_class=HTMLResponse,
)
async def ebook_edit(
    request: Request,
    session: DbSession,
    item_id: int,
    title: Annotated[str, Form()] = "",
    authors: Annotated[str, Form()] = "",
    isbn: Annotated[str, Form()] = "",
    series: Annotated[str, Form()] = "",
    series_index: Annotated[str, Form()] = "",
    publisher: Annotated[str, Form()] = "",
    published_date: Annotated[str, Form()] = "",
    subjects: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")

    meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
    meta.title = title.strip()
    meta.authors = _split_csv(authors)
    meta.isbn = isbn.strip()
    meta.series = series.strip()
    meta.series_index = series_index.strip()
    meta.publisher = publisher.strip()
    meta.published_date = published_date.strip()
    if meta.published_date and len(meta.published_date) >= 4 and meta.published_date[:4].isdigit():
        meta.year = int(meta.published_date[:4])
    meta.subjects = _split_csv(subjects)
    meta.description = description.strip()

    item.title = meta.title or item.title
    item.year = meta.year
    item.metadata_json = meta.model_dump_json()
    item.state = ItemState.DIRTY.value
    await session.commit()

    ctx = await detail_context(session, item, EbookMetadata, toast="Changes staged (dirty).")
    resp = render_template(request, "ebooks/_detail.html", ctx)
    return attach_items_updated_header(resp, [_ebook_row_update(item, meta)])


@router.post(
    "/{item_id}/save",
    response_class=HTMLResponse,
)
async def ebook_save(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")
    library = await session.get(Library, item.library_id)
    if library is None:
        raise HTTPException(status_code=404, detail="Library not found")

    root = await resolve_path(library.root_path)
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

    meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
    write_opf(opf_path, meta, unknown_elements=unknown)
    item.sidecar_mtime = opf_path.stat().st_mtime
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

    ctx = await detail_context(session, item, EbookMetadata, toast="Saved .opf sidecar to disk.")
    resp = render_template(request, "ebooks/_detail.html", ctx)
    return attach_items_updated_header(resp, [_ebook_row_update(item, meta)])


@router.get("/{item_id}/scrape", response_class=HTMLResponse)
async def ebook_scrape_modal(
    request: Request,
    session: DbSession,
    item_id: int,
) -> HTMLResponse:
    """Open Google Books search modal prefilled from ebook metadata."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")
    meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
    base = request.app.state.settings.base_url.rstrip("/")
    query_title = meta.title or item.title
    query_author = meta.authors[0] if meta.authors else ""
    query_isbn = meta.isbn
    candidates = None
    error: str | None = None
    if query_title.strip() or query_isbn.strip():
        provider = await get_google_books_provider(request, session)
        try:
            candidates = await provider.search(
                "ebook",
                SearchQuery(
                    title=query_title.strip(),
                    author=query_author.strip(),
                    isbn=query_isbn.strip(),
                ),
            )
            await session.commit()
        except ProviderError as exc:
            candidates = []
            error = str(exc)
    return render_template(
        request,
        "partials/_googlebooks_modal.html",
        {
            "modal_title": "Search Google Books (Ebook)",
            "search_url": f"{base}/ebooks/{item.id}/scrape/search",
            "apply_url": f"{base}/ebooks/{item.id}/scrape/apply",
            "target_pane": "#ebook-detail-pane",
            "show_isbn": True,
            "query_title": query_title,
            "query_author": query_author,
            "query_isbn": query_isbn,
            "candidates": candidates,
            "error": error,
        },
    )


@router.post(
    "/{item_id}/scrape/search",
    response_class=HTMLResponse,
)
async def ebook_scrape_search(
    request: Request,
    session: DbSession,
    item_id: int,
    title: Annotated[str, Form()],
    author: Annotated[str, Form()] = "",
    isbn: Annotated[str, Form()] = "",
) -> HTMLResponse:
    """Search Google Books for ebook candidates."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")

    provider = await get_google_books_provider(request, session)
    candidates = []
    error: str | None = None
    try:
        candidates = await provider.search(
            "ebook",
            SearchQuery(title=title.strip(), author=author.strip(), isbn=isbn.strip()),
        )
        await session.commit()
    except ProviderError as exc:
        error = str(exc)

    base = request.app.state.settings.base_url.rstrip("/")
    return render_template(
        request,
        "partials/_googlebooks_modal.html",
        {
            "modal_title": "Search Google Books (Ebook)",
            "search_url": f"{base}/ebooks/{item.id}/scrape/search",
            "apply_url": f"{base}/ebooks/{item.id}/scrape/apply",
            "target_pane": "#ebook-detail-pane",
            "show_isbn": True,
            "query_title": title.strip(),
            "query_author": author.strip(),
            "query_isbn": isbn.strip(),
            "candidates": candidates,
            "error": error,
        },
    )


@router.post(
    "/{item_id}/scrape/apply",
    response_class=HTMLResponse,
)
async def ebook_scrape_apply(
    request: Request,
    session: DbSession,
    item_id: int,
    provider_id: Annotated[str, Form()],
) -> HTMLResponse:
    """Fetch ebook metadata and cover from Google Books and stage on item."""
    item = await session.get(Item, item_id)
    if item is None or item.kind != ItemKind.EBOOK.value:
        raise HTTPException(status_code=404, detail="Ebook not found")
    library = await session.get(Library, item.library_id)
    if library is None:
        raise HTTPException(status_code=404, detail="Library not found")

    local_meta = EbookMetadata.model_validate_json(item.metadata_json or "{}")
    provider = await get_google_books_provider(request, session)
    fetched = cast(
        EbookMetadata, await provider.fetch("ebook", provider_id, local_meta.language or "en")
    )

    if not fetched.authors and local_meta.authors:
        fetched.authors = local_meta.authors
    if not fetched.series and local_meta.series:
        fetched.series = local_meta.series
        fetched.series_index = local_meta.series_index
    if not fetched.isbn and local_meta.isbn:
        fetched.isbn = local_meta.isbn
    if not fetched.title:
        fetched.title = local_meta.title or item.title

    root = await resolve_path(library.root_path)
    epub_path = resolve_within_root(item.rel_path, root)
    cover_path = epub_path.parent / "cover.jpg"
    await save_googlebooks_cover(
        session,
        request.app.state.http_client,
        provider,
        item,
        "ebook",
        provider_id,
        cover_path,
        root,
    )

    pids: dict[str, str] = json.loads(item.provider_ids_json or "{}")
    pids["googlebooks"] = fetched.googlebooks_id or provider_id
    item.title = fetched.title
    item.year = fetched.year
    item.provider_ids_json = json.dumps(pids)
    item.metadata_json = fetched.model_dump_json()
    item.state = ItemState.DIRTY.value
    await session.commit()

    ctx = await detail_context(
        session,
        item,
        EbookMetadata,
        toast="Applied Google Books metadata. Click Save .opf to write.",
    )
    resp = render_template(request, "ebooks/_detail.html", ctx)
    return attach_items_updated_header(resp, [_ebook_row_update(item, fetched)])


@router.get("/{item_id}/artwork/{art_type}")
async def serve_ebook_artwork(
    session: DbSession,
    item_id: int,
    art_type: str,
) -> FileResponse:
    return await serve_artwork(session, item_id, art_type)
