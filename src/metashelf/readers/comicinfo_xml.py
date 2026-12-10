"""ComicInfo.xml reader for sidecars (<comic>.xml) and embedded CBZ archives."""

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lxml import etree

from metashelf.domain.models import (
    AgeRating,
    ComicMetadata,
    ComicPageInfo,
    ComicPageType,
    Manga,
    YesNo,
)
from metashelf.readers._xml import element_text as _text
from metashelf.readers._xml import int_or_none as _int_or_none
from metashelf.readers._xml import split_csv as _split_csv

# All element names in the ComicInfo v2.0 schema (xs:sequence order is
# defined in writers.comicinfo_xml.SCHEMA_ORDER).
KNOWN_COMICINFO_TAGS = {
    "Title",
    "Series",
    "Number",
    "Count",
    "Volume",
    "AlternateSeries",
    "AlternateNumber",
    "AlternateCount",
    "Summary",
    "Notes",
    "Year",
    "Month",
    "Day",
    "Writer",
    "Penciller",
    "Inker",
    "Colorist",
    "Letterer",
    "CoverArtist",
    "Editor",
    "Publisher",
    "Imprint",
    "Genre",
    "Web",
    "PageCount",
    "LanguageISO",
    "Format",
    "BlackAndWhite",
    "Manga",
    "Characters",
    "Teams",
    "Locations",
    "ScanInformation",
    "StoryArc",
    "SeriesGroup",
    "AgeRating",
    "Pages",
    "CommunityRating",
    "MainCharacterOrTeam",
    "Review",
}


@dataclass
class ParsedComicInfo:
    """Result of reading a ComicInfo.xml document."""

    metadata: ComicMetadata
    unknown_elements: list[etree._Element]






def _sentinel_int(el: etree._Element | None) -> int | None:
    """Parse an xs:int element, normalizing the schema's -1 'unset' default to None."""
    value = _int_or_none(_text(el))
    return None if value is None or value == -1 else value


def _page_count(el: etree._Element | None) -> int | None:
    """Parse PageCount; schema defaults are -1/0 for 'unset'."""
    value = _int_or_none(_text(el))
    return None if value is None or value <= 0 else value


def _enum_or_unknown(enum_type: type[YesNo] | type[Manga] | type[AgeRating], raw: str) -> Any:
    """Parse a schema enumeration, falling back to its UNKNOWN member."""
    try:
        return enum_type(raw)
    except ValueError:
        return enum_type.UNKNOWN  # type: ignore[attr-defined]


def _parse_pages(root: etree._Element) -> list[ComicPageInfo]:
    pages_el = root.find("Pages")
    if pages_el is None:
        return []
    pages: list[ComicPageInfo] = []
    for page_el in pages_el.findall("Page"):
        image = _int_or_none(page_el.get("Image") or "")
        if image is None:
            continue
        types: list[ComicPageType] = []
        for raw in (page_el.get("Type") or "").split():
            try:
                types.append(ComicPageType(raw))
            except ValueError:
                continue
        size = _int_or_none(page_el.get("ImageSize") or "") or 0
        pages.append(
            ComicPageInfo(
                image=image,
                types=types or [ComicPageType.STORY],
                double_page=(page_el.get("DoublePage") or "").strip().lower() in ("true", "1"),
                image_size=size,
                key=page_el.get("Key") or "",
                bookmark=page_el.get("Bookmark") or "",
                image_width=_sentinel_int_from_attr(page_el.get("ImageWidth")),
                image_height=_sentinel_int_from_attr(page_el.get("ImageHeight")),
            )
        )
    return pages


def _sentinel_int_from_attr(raw: str | None) -> int | None:
    value = _int_or_none(raw or "")
    return None if value is None or value == -1 else value


def _community_rating(el: etree._Element | None) -> float | None:
    raw = _text(el)
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if 0 <= value <= 5 else None


def read_comicinfo_bytes(data: bytes) -> ParsedComicInfo:
    """Parse ComicInfo.xml bytes into ComicMetadata + preserved unknown XML elements."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=True)
    root = etree.fromstring(data, parser)
    if root.tag != "ComicInfo":
        raise ValueError(f"Expected <ComicInfo> root element, got <{root.tag}>")

    pencillers = _split_csv(_text(root.find("Penciller")))
    inkers = _split_csv(_text(root.find("Inker")))
    cover_artists = _split_csv(_text(root.find("CoverArtist")))
    artists: list[str] = []
    for name in pencillers + inkers + cover_artists:
        if name not in artists:
            artists.append(name)

    meta = ComicMetadata(
        title=_text(root.find("Title")),
        series=_text(root.find("Series")),
        number=_text(root.find("Number")),
        count=_sentinel_int(root.find("Count")),
        volume=_sentinel_int(root.find("Volume")),
        alternate_series=_text(root.find("AlternateSeries")),
        alternate_number=_text(root.find("AlternateNumber")),
        alternate_count=_sentinel_int(root.find("AlternateCount")),
        summary=_text(root.find("Summary")),
        notes=_text(root.find("Notes")),
        year=_sentinel_int(root.find("Year")),
        month=_sentinel_int(root.find("Month")),
        day=_sentinel_int(root.find("Day")),
        writers=_split_csv(_text(root.find("Writer"))),
        artists=artists,
        pencillers=pencillers,
        inkers=inkers,
        colorists=_split_csv(_text(root.find("Colorist"))),
        letterers=_split_csv(_text(root.find("Letterer"))),
        cover_artists=cover_artists,
        editors=_split_csv(_text(root.find("Editor"))),
        publisher=_text(root.find("Publisher")),
        imprint=_text(root.find("Imprint")),
        genres=_split_csv(_text(root.find("Genre"))),
        web=_text(root.find("Web")),
        page_count=_page_count(root.find("PageCount")),
        language_iso=_text(root.find("LanguageISO")),
        format=_text(root.find("Format")),
        black_and_white=_enum_or_unknown(YesNo, _text(root.find("BlackAndWhite"))),
        manga=_enum_or_unknown(Manga, _text(root.find("Manga"))),
        characters=_split_csv(_text(root.find("Characters"))),
        teams=_split_csv(_text(root.find("Teams"))),
        locations=_split_csv(_text(root.find("Locations"))),
        scan_information=_text(root.find("ScanInformation")),
        story_arc=_text(root.find("StoryArc")),
        series_group=_text(root.find("SeriesGroup")),
        age_rating=_enum_or_unknown(AgeRating, _text(root.find("AgeRating"))),
        pages=_parse_pages(root),
        community_rating=_community_rating(root.find("CommunityRating")),
        main_character_or_team=_text(root.find("MainCharacterOrTeam")),
        review=_text(root.find("Review")),
    )
    unknown = [
        el
        for el in root
        if isinstance(el.tag, str) and el.tag not in KNOWN_COMICINFO_TAGS
    ]
    return ParsedComicInfo(metadata=meta, unknown_elements=unknown)


def read_comicinfo_file(path: Path) -> ParsedComicInfo:
    """Read and parse a sidecar <comic>.xml file."""
    return read_comicinfo_bytes(path.read_bytes())


def read_cbz_embedded_comicinfo(cbz_path: Path) -> ParsedComicInfo | None:
    """Read an embedded ComicInfo.xml inside a CBZ ZIP archive without modifying it."""
    with zipfile.ZipFile(cbz_path, "r") as zf:
        for name in zf.namelist():
            if Path(name).name.lower() == "comicinfo.xml":
                return read_comicinfo_bytes(zf.read(name))
    return None
