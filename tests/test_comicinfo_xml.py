"""Tests for ComicInfo.xml writer/reader round-trip and CBZ first-page cover extraction."""

import zipfile
from io import BytesIO
from pathlib import Path

from lxml import etree
from PIL import Image

from metashelf.domain.models import (
    AgeRating,
    ComicMetadata,
    ComicPageInfo,
    ComicPageType,
    Manga,
    YesNo,
)
from metashelf.readers.comicinfo_xml import read_comicinfo_bytes, read_comicinfo_file
from metashelf.writers.comic_cover import extract_cbz_first_page_cover
from metashelf.writers.comicinfo_xml import render_comicinfo_xml, write_comicinfo_xml

GOLDEN = Path(__file__).parent / "fixtures" / "comicinfo" / "batman_golden.xml"


def _normalize_xml(xml_bytes: bytes) -> str:
    parser = etree.XMLParser(remove_blank_text=True)
    root = etree.fromstring(xml_bytes, parser)
    return etree.tostring(root, encoding="unicode", pretty_print=True)


def test_comicinfo_golden_round_trip_and_bak(tmp_path: Path) -> None:
    parsed = read_comicinfo_file(GOLDEN)
    assert parsed.metadata.series == "Batman"
    assert parsed.metadata.number == "1"
    assert parsed.metadata.volume == 3
    assert parsed.metadata.writers == ["Tom King"]
    assert parsed.metadata.manga is Manga.NO
    assert parsed.unknown_elements == []

    out = tmp_path / "Batman #001 (2016).xml"
    out.write_text("<ComicInfo><Title>Old</Title></ComicInfo>", encoding="utf-8")
    write_comicinfo_xml(out, parsed.metadata, unknown_elements=parsed.unknown_elements)

    assert (tmp_path / "Batman #001 (2016).xml.bak").exists()
    assert _normalize_xml(out.read_bytes()) == _normalize_xml(GOLDEN.read_bytes())


def test_extract_cbz_first_page_cover_leaves_archive_untouched(tmp_path: Path) -> None:
    buf = BytesIO()
    Image.new("RGB", (180, 260), color=(20, 20, 20)).save(buf, format="PNG")

    cbz_path = tmp_path / "Batman #001.cbz"
    with zipfile.ZipFile(cbz_path, "w") as zf:
        zf.writestr("002.png", buf.getvalue())
        zf.writestr("001.png", buf.getvalue())

    orig_bytes = cbz_path.read_bytes()
    target = tmp_path / "Batman #001.jpg"
    info = extract_cbz_first_page_cover(cbz_path, target)

    assert info is not None
    assert info.width == 180
    assert info.height == 260
    assert target.is_file()
    assert cbz_path.read_bytes() == orig_bytes


# --- ComicInfo v2.0 XSD compliance (vendored upstream schema) ---

SCHEMA_V2 = etree.XMLSchema(
    etree.parse(str(Path(__file__).parent / "fixtures" / "comicinfo" / "ComicInfo_v2.xsd"))
)


def _assert_valid_v2(xml_bytes: bytes) -> None:
    assert SCHEMA_V2.validate(etree.fromstring(xml_bytes)), SCHEMA_V2.error_log


def _full_metadata() -> ComicMetadata:
    return ComicMetadata(
        title="T",
        series="S",
        number="1",
        count=12,
        volume=3,
        alternate_series="AS",
        alternate_number="5",
        alternate_count=9,
        summary="Sum",
        notes="N",
        year=2016,
        month=8,
        day=1,
        writers=["W1", "W2"],
        pencillers=["P"],
        inkers=["I"],
        colorists=["C"],
        letterers=["L"],
        cover_artists=["CA"],
        editors=["E"],
        publisher="DC",
        imprint="Vertigo",
        genres=["Superhero"],
        web="https://example.com/issue",
        page_count=24,
        language_iso="en",
        format="Comic",
        black_and_white=YesNo.NO,
        manga=Manga.YES_AND_RIGHT_TO_LEFT,
        characters=["Batman"],
        teams=["Justice League"],
        locations=["Gotham City"],
        scan_information="Scanned at 300dpi",
        story_arc="I Am Gotham",
        series_group="Batman (2016)",
        age_rating=AgeRating.TEEN,
        pages=[
            ComicPageInfo(image=0, types=[ComicPageType.FRONT_COVER]),
            ComicPageInfo(
                image=1,
                types=[ComicPageType.STORY],
                double_page=True,
                image_size=12345,
                key="p1",
                bookmark="Start",
                image_width=1000,
                image_height=1500,
            ),
        ],
        community_rating=4.5,
        main_character_or_team="Batman",
        review="Great issue",
    )


def test_writer_output_validates_against_v2_xsd() -> None:
    _assert_valid_v2(render_comicinfo_xml(_full_metadata()))


def test_golden_fixture_validates_against_v2_xsd() -> None:
    _assert_valid_v2(GOLDEN.read_bytes())


SCHEMA_ORDERED_INPUT = b"""<?xml version="1.0" encoding="UTF-8"?>
<ComicInfo><Title>T</Title><Series>S</Series><Number>1</Number><Count>12</Count><Volume>1</Volume>
<Summary>x</Summary><Year>2020</Year><Publisher>P</Publisher><Imprint>Vertigo</Imprint>
<Genre>G</Genre><Web>https://example.com</Web><PageCount>20</PageCount><LanguageISO>en</LanguageISO>
<BlackAndWhite>No</BlackAndWhite><StoryArc>Arc1</StoryArc><AgeRating>Teen</AgeRating>
<CommunityRating>4.5</CommunityRating></ComicInfo>"""


def test_schema_ordered_file_round_trips_valid_and_preserved() -> None:
    parsed = read_comicinfo_bytes(SCHEMA_ORDERED_INPUT)
    meta = parsed.metadata
    assert meta.count == 12
    assert meta.imprint == "Vertigo"
    assert meta.language_iso == "en"
    assert meta.black_and_white is YesNo.NO
    assert meta.story_arc == "Arc1"
    assert meta.age_rating is AgeRating.TEEN
    assert meta.community_rating == 4.5

    out = render_comicinfo_xml(meta, unknown_elements=parsed.unknown_elements)
    _assert_valid_v2(out)


def test_unknown_element_inserted_at_schema_position() -> None:
    # Translator is a v2.1-draft element sitting between Imprint and Genre;
    # MetaShelf doesn't map it, so it round-trips as a preserved unknown and
    # must be re-inserted at that position, not appended at the end.
    data = (
        b"<ComicInfo><Series>S</Series><Publisher>P</Publisher><Imprint>Vertigo</Imprint>"
        b"<Translator>Jane</Translator><Genre>G</Genre><CustomThing>x</CustomThing></ComicInfo>"
    )
    parsed = read_comicinfo_bytes(data)
    assert [el.tag for el in parsed.unknown_elements] == ["Translator", "CustomThing"]

    root = etree.fromstring(render_comicinfo_xml(parsed.metadata, parsed.unknown_elements))
    tags = [el.tag for el in root]
    assert tags.index("Imprint") < tags.index("Translator") < tags.index("Genre")
    # Non-schema elements keep their relative order at the end.
    assert tags.index("CustomThing") > tags.index("Genre")


def test_sentinel_defaults_normalized_to_none() -> None:
    data = (
        b"<ComicInfo><Series>S</Series><Count>-1</Count><Volume>-1</Volume>"
        b"<AlternateCount>-1</AlternateCount><Year>-1</Year><Month>-1</Month><Day>-1</Day>"
        b"<PageCount>0</PageCount></ComicInfo>"
    )
    meta = read_comicinfo_bytes(data).metadata
    assert meta.count is None
    assert meta.volume is None
    assert meta.alternate_count is None
    assert meta.year is None
    assert meta.month is None
    assert meta.day is None
    assert meta.page_count is None


def test_pages_round_trip() -> None:
    data = (
        b"<ComicInfo><Series>S</Series><Pages>"
        b'<Page Image="0" Type="FrontCover" ImageSize="999"/>'
        b'<Page Image="1" Type="Story" DoublePage="true" Key="k" Bookmark="b" '
        b'ImageWidth="1000" ImageHeight="1500"/>'
        b"</Pages></ComicInfo>"
    )
    parsed = read_comicinfo_bytes(data)
    assert len(parsed.metadata.pages) == 2
    assert parsed.metadata.pages[0].types == [ComicPageType.FRONT_COVER]
    assert parsed.metadata.pages[0].image_size == 999
    assert parsed.metadata.pages[1].double_page is True
    assert parsed.metadata.pages[1].image_width == 1000

    _assert_valid_v2(render_comicinfo_xml(parsed.metadata, parsed.unknown_elements))
