"""ComicInfo.xml sidecar writer (schema v2.0 element order)."""

from copy import deepcopy
from pathlib import Path

from lxml import etree

from metashelf.domain.models import AgeRating, ComicMetadata, Manga, YesNo
from metashelf.writers.atomic import atomic_write_bytes

# Element order of the ComicInfo v2.0 xs:sequence (upstream
# comicinfo/comicinfo schema/v2.0/ComicInfo.xsd). The v2.1-draft elements
# (Translator, Tags, StoryArcNumber, GTIN) are interleaved at their draft
# positions so preserved unknown elements land in a sensible spot.
SCHEMA_ORDER = [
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
    "Translator",  # v2.1 draft
    "Genre",
    "Tags",  # v2.1 draft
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
    "StoryArcNumber",  # v2.1 draft
    "SeriesGroup",
    "AgeRating",
    "Pages",
    "CommunityRating",
    "MainCharacterOrTeam",
    "Review",
    "GTIN",  # v2.1 draft
]
_SCHEMA_INDEX = {tag: i for i, tag in enumerate(SCHEMA_ORDER)}


def _add_text(parent: etree._Element, tag: str, value: str | None) -> None:
    if value:
        el = etree.SubElement(parent, tag)
        el.text = value


def _add_int(parent: etree._Element, tag: str, value: int | None) -> None:
    if value is not None:
        _add_text(parent, tag, str(value))


def _add_csv(parent: etree._Element, tag: str, values: list[str]) -> None:
    _add_text(parent, tag, ", ".join(values))


def _render_pages(root: etree._Element, meta: ComicMetadata) -> None:
    if not meta.pages:
        return
    pages_el = etree.SubElement(root, "Pages")
    for page in meta.pages:
        attrs: dict[str, str] = {"Image": str(page.image)}
        if page.types:
            attrs["Type"] = " ".join(t.value for t in page.types)
        if page.double_page:
            attrs["DoublePage"] = "true"
        if page.image_size:
            attrs["ImageSize"] = str(page.image_size)
        if page.key:
            attrs["Key"] = page.key
        if page.bookmark:
            attrs["Bookmark"] = page.bookmark
        if page.image_width is not None:
            attrs["ImageWidth"] = str(page.image_width)
        if page.image_height is not None:
            attrs["ImageHeight"] = str(page.image_height)
        etree.SubElement(pages_el, "Page", attrs)


def _insert_unknown_elements(
    root: etree._Element,
    unknown_elements: list[etree._Element],
) -> None:
    """Insert preserved elements at their schema-sequence position.

    Elements whose tag is not in the v2.0 sequence (custom/third-party
    extensions, or v2.1-draft tags handled above) are appended at the end
    in their original relative order.
    """
    for el in unknown_elements:
        node = deepcopy(el)
        idx = _SCHEMA_INDEX.get(node.tag) if isinstance(node.tag, str) else None
        if idx is None:
            root.append(node)
            continue
        for child in root:
            child_idx = _SCHEMA_INDEX.get(child.tag) if isinstance(child.tag, str) else None
            if child_idx is not None and child_idx > idx:
                child.addprevious(node)
                break
        else:
            root.append(node)


def render_comicinfo_xml(
    meta: ComicMetadata,
    unknown_elements: list[etree._Element] | None = None,
) -> bytes:
    """Serialize ComicMetadata to ComicInfo.xml bytes preserving unknown XML elements."""
    root = etree.Element("ComicInfo")

    _add_text(root, "Title", meta.title)
    _add_text(root, "Series", meta.series)
    _add_text(root, "Number", meta.number)
    _add_int(root, "Count", meta.count)
    _add_int(root, "Volume", meta.volume)
    _add_text(root, "AlternateSeries", meta.alternate_series)
    _add_text(root, "AlternateNumber", meta.alternate_number)
    _add_int(root, "AlternateCount", meta.alternate_count)
    _add_text(root, "Summary", meta.summary)
    _add_text(root, "Notes", meta.notes)
    _add_int(root, "Year", meta.year)
    _add_int(root, "Month", meta.month)
    _add_int(root, "Day", meta.day)

    _add_csv(root, "Writer", meta.writers)
    pencillers = meta.pencillers or meta.artists
    _add_csv(root, "Penciller", pencillers)
    _add_csv(root, "Inker", meta.inkers)
    _add_csv(root, "Colorist", meta.colorists)
    _add_csv(root, "Letterer", meta.letterers)
    _add_csv(root, "CoverArtist", meta.cover_artists)
    _add_csv(root, "Editor", meta.editors)
    _add_text(root, "Publisher", meta.publisher)
    _add_text(root, "Imprint", meta.imprint)
    _add_csv(root, "Genre", meta.genres)
    _add_text(root, "Web", meta.web)
    _add_int(root, "PageCount", meta.page_count)
    _add_text(root, "LanguageISO", meta.language_iso)
    _add_text(root, "Format", meta.format)
    if meta.black_and_white is not YesNo.UNKNOWN:
        _add_text(root, "BlackAndWhite", meta.black_and_white.value)
    if meta.manga is not Manga.UNKNOWN:
        _add_text(root, "Manga", meta.manga.value)
    _add_csv(root, "Characters", meta.characters)
    _add_csv(root, "Teams", meta.teams)
    _add_csv(root, "Locations", meta.locations)
    _add_text(root, "ScanInformation", meta.scan_information)
    _add_text(root, "StoryArc", meta.story_arc)
    _add_text(root, "SeriesGroup", meta.series_group)
    if meta.age_rating is not AgeRating.UNKNOWN:
        _add_text(root, "AgeRating", meta.age_rating.value)
    _render_pages(root, meta)
    if meta.community_rating is not None:
        _add_text(root, "CommunityRating", f"{meta.community_rating:.2f}".rstrip("0").rstrip("."))
    _add_text(root, "MainCharacterOrTeam", meta.main_character_or_team)
    _add_text(root, "Review", meta.review)

    if unknown_elements:
        _insert_unknown_elements(root, unknown_elements)

    return etree.tostring(
        root,
        encoding="UTF-8",
        xml_declaration=True,
        pretty_print=True,
        standalone=True,
    )


def write_comicinfo_xml(
    target: Path,
    meta: ComicMetadata,
    unknown_elements: list[etree._Element] | None = None,
) -> None:
    """Atomically write <comic>.xml with .bak backup."""
    atomic_write_bytes(target, render_comicinfo_xml(meta, unknown_elements=unknown_elements))
