# ComicInfo.xml Schema Notes

Source: upstream ComicInfo schema repo (`comicinfo/comicinfo`, schemas in
`schema/v1.0`, `schema/v2.0`; drafts in `drafts/v2.1`), verified against
`schema/v2.0/ComicInfo.xsd`. A pristine copy of the v2.0 XSD is vendored at
`tests/fixtures/comicinfo/ComicInfo_v2.xsd` and used by the validation tests
in `tests/test_comicinfo_xml.py`.

## Target version: v2.0
- v1.0 lacks `Day`, `Manga`'s `YesAndRightToLeft`, `Characters/Teams/Locations/
  ScanInformation/StoryArc/SeriesGroup/AgeRating`, `CommunityRating`,
  `MainCharacterOrTeam`, `Review`, and `Bookmark` page attributes.
- v2.1 is still a draft (adds `Translator`, `Tags`, `StoryArcNumber`, `GTIN`;
  changes `Rating` fractionDigits 2 → 1). Writer output targets v2.0; those
  draft elements, when present in existing files, are preserved as unknown
  elements and re-inserted at their draft sequence positions.

## Sidecar vs Embedded Archive
- Sidecar files saved next to `<comic>.cbz`:
  - `<comic>.xml` (ComicInfo.xml schema)
  - `<comic>.jpg` (cover image)
- The `.cbz` archive itself is **never modified**.
- On scan: if `<comic>.xml` exists, it wins; otherwise, if `ComicInfo.xml` is
  embedded inside the `.cbz` ZIP archive, the scanner reads it to prefill fields.

## Root Element & Fields (`<ComicInfo>`, v2.0 `xs:sequence` order)
The writer emits elements in exact schema sequence (the XSD is a strict
sequence — out-of-order elements fail validation):

`Title`, `Series`, `Number`, `Count`, `Volume`, `AlternateSeries`,
`AlternateNumber`, `AlternateCount`, `Summary`, `Notes`, `Year`, `Month`,
`Day`, `Writer`, `Penciller`, `Inker`, `Colorist`, `Letterer`, `CoverArtist`,
`Editor`, `Publisher`, `Imprint`, `Genre`, `Web`, `PageCount`, `LanguageISO`,
`Format`, `BlackAndWhite`, `Manga`, `Characters`, `Teams`, `Locations`,
`ScanInformation`, `StoryArc`, `SeriesGroup`, `AgeRating`, `Pages`,
`CommunityRating`, `MainCharacterOrTeam`, `Review`

Notes:
- All elements are optional (`minOccurs=0`); empty values are omitted.
- `<Number>` is `xs:string` (e.g. `"1"`, `"1.5"`, `"Annual 1"`).
- People/genre/character/team/location fields are comma-separated strings.
- Enumerations: `BlackAndWhite` ∈ {Unknown, No, Yes};
  `Manga` ∈ {Unknown, No, Yes, YesAndRightToLeft};
  `AgeRating` ∈ the 15 v2.0 values (Unknown … X18+). `Unknown` values are omitted.
- `<Pages>` contains `<Page>` children with attributes `Image` (required),
  `Type` (space-separated `ComicPageType` list), `DoublePage`, `ImageSize`,
  `Key`, `Bookmark`, `ImageWidth`, `ImageHeight`.
- `<CommunityRating>` is a decimal 0–5 with at most 2 fraction digits.
- Schema sentinel defaults (`-1` for int fields, `0` for `PageCount`) are
  normalized to `None` on read and omitted on write.
- Elements MetaShelf doesn't map (custom or future-schema tags) are preserved
  on re-save and re-inserted at their schema-sequence position when the tag
  is known, otherwise appended at the end (non-schema tags cannot validate
  against the XSD regardless of position).
