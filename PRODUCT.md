# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

A single self-hosted operator on a trusted LAN or behind an authenticating reverse proxy (Caddy, Traefik, Authelia, or similar), managing their own movies, TV shows, music, ebooks, and comics from a desktop browser. Primary job: organize a personal media library, attach metadata/artwork/subtitles/lyrics from online providers, and save portable sidecar files next to the media.

## Product Purpose

MetaShelf is a self-hosted, headless metadata manager for movies, TV shows, music, ebooks (EPUB), and comics (CBZ). It scans configured library roots, matches items to online metadata providers, lets the operator review and edit fields, and writes standard sidecar metadata, artwork, subtitles, and lyrics next to the media files. It runs in Docker on Linux and is used from a web browser.

Success means the operator can scan a library, auto-match or manually correct items, save sidecar files that other media tools (Kodi, Jellyfin, etc.) understand, and rebuild the full state from disk sidecars if the index database is lost.

## Positioning

Filesystem-first and file-preserving: the media filesystem is the source of truth, the SQLite database is a rebuildable index/cache, and metadata is written as standard sidecars (Kodi NFO, OPF, ComicInfo.xml, `.srt`, `.lrc`) and artwork next to the media without ever modifying media files. One tool covers all five media types plus subtitles and lyrics, with a MediaElch-style two-pane web UI.

## Operating Context

- Deployed headless in Docker on a Linux server; `/config` holds the SQLite database, cache, thumbnails, and logs; one or more media mounts are read-write for sidecars.
- Used from a desktop browser; interface is desktop-first and usable on tablet.
- No built-in authentication: must run on a trusted LAN or behind a reverse proxy that authenticates users (ADR 0009).
- Libraries can live on local disks or network filesystems (SMB/NFS), where mtime/inotify are unreliable; scheduled rescans and the `metashelf rebuild-index` CLI support recovery and consistency.
- Operators supply provider API keys via environment variables or the Settings UI.
- Provider terms, attribution, and quotas (TMDB, fanart.tv, Google Books, Comic Vine, OpenSubtitles, MusicBrainz, LRCLIB) apply to metadata/subtitle/lyric fetching.

## Capabilities and Constraints

- Supported media kinds: movies, TV shows (show/season/episode, multi-episode files, specials), music (artist/album/track), ebooks (EPUB), comics (CBZ).
- Sidecar formats: Kodi-compatible NFOs (preserving unknown XML elements), OPF for ebooks, ComicInfo.xml sidecars for comics (reader also accepts embedded ComicInfo.xml; sidecar wins), `.srt` subtitles, `.lrc`/`.txt` lyrics, and artwork files.
- Providers: TMDB (movies/TV), fanart.tv (TV artwork), MusicBrainz + Cover Art Archive (music), Open Library + Google Books (ebooks), Comic Vine (comics), OpenSubtitles REST API v1 (subtitles), LRCLIB (lyrics). Provider keys are optional where the API allows, required where it does not.
- Atomic sidecar writes (temp file in the same directory, then rename) with one-generation `.bak` backups; media files are never modified.
- Rebuildable SQLite (WAL) index with Alembic migrations; rebuild from sidecars on disk via CLI.
- Background job queue persisted in SQLite (scan, auto-match, fetch metadata/artwork, write sidecars, batch operations, subtitles, lyrics), with progress, error capture, cancellation, cron-based scheduled rescans, and optional `watchfiles` filesystem watcher.
- Batch actions with multi-select and dry-run diff preview; manual choices are kept across rescans and not overwritten by auto-match.
- Per-library settings (paths, sidecar naming, languages, artwork limits), settings export/import.
- Security constraints: path traversal confinement to configured library roots, SSRF-safe artwork downloads restricted to provider URLs, Pillow image validation, response size/content-type limits, per-provider rate limiting and caching. No built-in auth/CSRF; proxy or LAN boundary is required.
- Web-only architecture: Python 3.12, FastAPI, Jinja2 server-rendered HTML, HTMX 2, Tailwind CSS + DaisyUI 5, vanilla JS only where HTMX cannot do the job; no SPA framework and no native mobile apps.
- Non-goals for v1: playback/transcoding, downloading or renaming/moving media, multi-user roles, writing tags inside media archives, speech-recognition subtitle/lyric generation.
- Offline-testable: tests must run without network access; provider HTTP calls are mocked/replayed from recorded fixtures with `respx`.
- Observability: structured JSON logging, `/healthz`, `/metrics`.

## Brand Commitments

- Existing product name: MetaShelf (no other brand assets, voice guide, or identity constraints established).

## Evidence on Hand

- `README.md`: feature list, deployment/configuration, CLI and dev workflow.
- `docs/PLAN.md`: product scope, UI specification, architecture, and phases.
- `docs/adr/0001-architecture-and-stack.md` through `0009-remove-built-in-auth.md`: accepted decisions (stack, matching, normalized metadata, per-media domain/sidecar choices, subtitle/lyrics protocols, per-library prefs/CLI, no built-in auth).
- `docs/providers.md`, `docs/subtitles-and-lyrics.md`, sidecar format notes (`docs/kodi-nfo-*.md`, `docs/opf-ebook.md`, `docs/comicinfo-xml.md`), and `docs/open-questions.md`.
- `tests/fixtures/`: recorded provider API responses for TMDB, fanart.tv, MusicBrainz, Cover Art Archive, Open Library, Google Books, Comic Vine, OpenSubtitles, and LRCLIB; golden NFO, OPF, and ComicInfo.xml files.
- `src/metashelf/web/templates/` and `src/metashelf/web/static/`: incumbent web UI implementation.
- Absent: product screenshots, testimonials, pricing, benchmarks, or user research. Synthetic 50k-item tests exist for pagination/performance only; do not cite as production benchmarks.

## Product Principles

1. **Filesystem is the source of truth.** The database is a rebuildable index/cache; deleting it and rescanning restores state from sidecars.
2. **Never destroy user data.** Never modify media files; write sidecars atomically with `.bak` backups; support dry-run for batch changes and preserve manual choices.
3. **Interoperate with existing media tools.** Emit standard Kodi/OPF/ComicInfo sidecar and artwork conventions; adopt existing sidecars rather than blindly overwriting them.
4. **Server-rendered simplicity.** Use FastAPI/Jinja/HTMX fragments and a boring, well-known stack; keep logic testable offline via recorded provider fixtures.
5. **Secure by default within a documented trust boundary.** Confine paths to library roots, restrict artwork downloads, validate images, rate-limit providers, and rely on LAN/reverse-proxy auth rather than a built-in login system.

## Accessibility & Inclusion

- No formal accessibility standard (e.g., WCAG level) has been committed.
- Existing baseline to preserve: ARIA landmarks/labels, skip-to-main link, `aria-live` toast/status region, arrow-key navigation in library lists, Ctrl/Cmd+S save shortcut, and light/dark theme toggle.
