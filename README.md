# MetaShelf

Self-hosted metadata manager for **movies**, **TV shows**, **music**, **ebooks (EPUB)**, and **comics (CBZ)**. Runs headless in Docker on Linux and saves sidecar metadata, artwork, subtitles, and lyrics next to your media files.

## Features

- **Filesystem as source of truth:** Never modifies media files (MKV/MP4/MP3/FLAC/EPUB/CBZ); writes standard sidecars (`*.nfo`, `*.opf`, `ComicInfo.xml`, `*.srt`, `*.lrc`) and artwork (`poster.jpg`, `fanart.jpg`, `cover.jpg`, `folder.jpg`) atomically with `.bak` backups.
- **5 Media Types:**
  - **Movies & TV Shows:** Kodi-compatible NFO reader/writer (preserving unknown XML tags), TMDB and fanart.tv providers (fanart.tv supplies extra TV artwork from TVDB IDs).
  - **Music:** Artist/Album/Track NFOs, MusicBrainz + Cover Art Archive, and LRCLIB synced/plain lyrics (`.lrc`).
  - **Ebooks:** EPUB OPF/DC metadata + Open Library & Google Books providers.
  - **Comics:** `ComicInfo.xml` sidecars (including `<Manga>` reading direction and `<Web>` source URL), Comic Vine & Google Books providers, and sidecar cover linking (`<name>.jpg` / `<name>-poster.*`) with automatic CBZ page-1 extraction.
  - **Subtitles:** OpenSubtitles REST API v1 with movie file hashing and `.srt` sidecars.
- **Web UI:** FastAPI + HTMX + Tailwind/DaisyUI two-pane library views, instant-search Google Books modal for ebooks/comics, folder-level bulk editing with `*varies*` dropdowns and **Save All** sidecar writing, multi-select batch actions with dry-run diff preview, per-library settings, and settings export/import.
- **Automation & CLI:** Cron-based scheduled rescans, optional filesystem watcher (`METASHELF_WATCH_ENABLED=true`), and `metashelf rebuild-index` CLI.
- **Security & Observability:** Designed for local LAN or reverse-proxy deployments (no built-in login), library path traversal confinement, SSRF & Pillow artwork validation, structured JSON logging, `/healthz`, and `/metrics`.

## Quick Start (Docker)

```bash
# Edit environment variables in docker-compose.yml as needed
docker compose up -d --build
```

Then open `http://localhost:8000`. Place MetaShelf behind a reverse proxy (e.g., Caddy, Traefik, or Authelia) if exposing it beyond your local LAN.

Published `ghcr.io/syfq91/metashelf:latest` images are produced from `main`; use
`docker compose pull && docker compose up -d` to deploy those instead of building.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `METASHELF_CONFIG_DIR` | `/config` | SQLite database and thumbnails directory |
| `METASHELF_DATABASE_URL` | unset | Override the default `sqlite+aiosqlite:///<config>/metashelf.db` |
| `METASHELF_BASE_URL` | `""` | Prefix for generated URLs when behind a reverse proxy |
| `METASHELF_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `METASHELF_LOG_FORMAT` | `json` | `json` or `text` |
| `METASHELF_WATCH_ENABLED` | `false` | Enable `watchfiles` filesystem watcher |
| `METASHELF_TMDB_API_KEY` | `""` | Default TMDB v3 API key |
| `METASHELF_FANART_API_KEY` | `""` | Default fanart.tv API key |
| `METASHELF_GOOGLE_BOOKS_API_KEY` | `""` | Default Google Books API key |
| `METASHELF_COMICVINE_API_KEY` | `""` | Default Comic Vine API key |
| `METASHELF_OPENSUBTITLES_API_KEY` | `""` | OpenSubtitles API key |
| `METASHELF_OPENSUBTITLES_USERNAME` | `""` | OpenSubtitles username |
| `METASHELF_OPENSUBTITLES_PASSWORD` | `""` | OpenSubtitles password |

Provider keys can also be stored from the Settings UI; UI values take precedence
where supported.

## CLI

Rebuild the SQLite index from sidecars on disk:

```bash
metashelf rebuild-index --config-dir /config
```

## Development

```bash
uv sync --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest

# Build the stylesheet used by the app (also done in the Docker image)
npm ci
npm run build:css
```
