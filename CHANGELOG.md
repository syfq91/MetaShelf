# Changelog

All notable changes to this project will be documented in this file.

## [Unreleased]

### Added
- Folder-level bulk editing for Comics and Ebooks: clicking a group header opens a bulk editor for all items in the folder (the `▸`/`▾` chevron continues to toggle expand/collapse). Shared values display normally, differing fields show a `*varies*` dropdown with distinct existing values and a `Custom value...` input, untouched `*varies*` fields preserve each item's value, and **Save All ComicInfo XML** / **Save All .opf** writes sidecars for the entire folder.
- **Manga / Reading Direction** (`<Manga>`) dropdown (`Unknown`, `No`, `Yes`, `YesAndRightToLeft`) in both the single comic detail editor and folder bulk edit form.
- Comic scanner now recognizes `<name>-poster.jpg`, `<name>-poster.jpeg`, and `<name>-poster.png` sidecar covers before falling back to extracting CBZ page 1 as `<name>.jpg`.
- Google Books comic fetches now save `infoLink` (falling back to `canonicalVolumeLink`) to `ComicMetadata.web`, which writes `<Web>` in `ComicInfo.xml`.

### Changed
- Opening the **Search Google Books** modal for Comics or Ebooks now immediately executes the search using the prefilled metadata instead of requiring an extra click.
- Code-quality audit cleanup: removed the dead pre-LAN auth subsystem (`User` table dropped via migration 0002, along with the write-only `item.scanned_at` column), deleted the unwired TheTVDB provider and wired fanart.tv into TV artwork filling (new Settings field), atomic job claiming with working cancellation, SQL-side scheduler library filtering and a self-restarting watcher, shared provider rate limiting with retry backoff, streamed/capped artwork downloads with per-hop redirect validation, logging at previously silent exception sites (ruff `BLE` now enforced), deduplicated reader/scanner/router helpers, `JobType`/`JobStatus` enums, and pagination (50/page infinite scroll) for the TV, music, ebooks and comics indexes.

### Fixed
- Single and bulk edits/saves/Google Books applies on Comics and Ebooks now emit `HX-Trigger: metashelf:items-updated` so the left list pane updates titles, issue/volume numbers, and state dots in place without losing scroll or expanded folder state.
- Fixed the `complete` state dot in the Comics and Ebooks list panes to show `bg-success` instead of muted grey.
- Added Alembic migration `0005_strip_unmatched_comic_series_tags` to strip stale trailing parenthetical/bracketed release tags (e.g. `(Digital) (danke-Empire)`) from previously scanned unmatched comic `series` values, preserving clean/embedded `ComicInfo.xml` titles and skipping tag-only strings.

## [0.1.0] - 2026-11-27

### Added
- **Phase 0–1 (Core & Movies):** FastAPI + SQLite (WAL) + Alembic, session auth with CSRF & rate limiting, path confinement, atomic sidecar writes with `.bak`, movie scanner/parser, Kodi movie NFO reader/writer, TMDB provider, artwork downloader with SSRF/Pillow validation, background job queue, and two-pane Movies UI.
- **Phase 2 (TV Shows):** TV show/season/episode scanner & parser, Kodi TV NFO readers/writers, TheTVDB v4, TMDB TV, and fanart.tv providers, and TV Shows UI.
- **Phase 3 (Music):** Artist/album/track scanner, Kodi music NFO readers/writers, MusicBrainz + Cover Art Archive providers, and Music UI.
- **Phase 4 (Ebooks & Comics):** EPUB OPF/DC and `ComicInfo.xml` readers/writers, ebook/comic scanners & parsers, Open Library, Google Books, and Comic Vine providers, and Ebooks/Comics UI.
- **Phase 5 (Subtitles & Lyrics):** OpenSubtitles v1 provider with file hashing, `.srt` subtitle writer, LRCLIB `.lrc` lyrics provider/writer, and UI integration.
- **Phase 6 (Multi-item & Polish):** Search/filter/sort polish across libraries.
- **Phase 7 (Batch & Automation):** Multi-select batch actions with dry-run diff preview, cron rescan scheduler & optional `watchfiles` watcher, per-library preferences, settings export/import, `metashelf rebuild-index` CLI, ARIA landmarks, keyboard shortcuts, and HTMX error toasts.
- **Phase 8 (Hardening & Release):** Security test suite (path traversal, SSRF, image validation, rate limits), 50k-item synthetic pagination/index benchmark, structured JSON logging, `/metrics` Prometheus endpoint, README, and GHCR Docker release workflow.
