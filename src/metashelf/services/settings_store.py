"""Key-value settings persisted in the `setting` table.

This is the single home for setting keys and accessors so jobs, services and
web routers can all depend on it without the web layer being imported by
background code. Values are JSON-encoded strings; helpers only flush —
committing is the caller's responsibility (route/job boundary).
"""

import json

from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Setting

SETTING_TMDB_KEY = "tmdb_api_key"
SETTING_GOOGLE_BOOKS_KEY = "google_books_api_key"
SETTING_FANART_KEY = "fanart_api_key"
SETTING_COMICVINE_KEY = "comicvine_api_key"
SETTING_LANGUAGE = "metadata_language"
SETTING_MOVIE_NAMING = "movie_naming_scheme"


async def get_setting_value(session: AsyncSession, key: str, default: str = "") -> str:
    """Return the stored setting for ``key``, or ``default`` when unset."""
    row = await session.get(Setting, key)
    if row is None:
        return default
    val = json.loads(row.value_json)
    return str(val) if val is not None else default


async def set_setting_value(session: AsyncSession, key: str, value: str) -> None:
    """Store ``value`` under ``key`` (flushed, not committed)."""
    row = await session.get(Setting, key)
    encoded = json.dumps(value)
    if row is None:
        session.add(Setting(key=key, value_json=encoded))
    else:
        row.value_json = encoded
