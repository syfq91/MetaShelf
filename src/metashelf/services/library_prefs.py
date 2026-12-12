"""Per-library preferences stored in the `setting` table (ADR 0008)."""
from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from metashelf.db.models import Setting
from metashelf.services.settings_store import (
    SETTING_LANGUAGE,
    SETTING_MOVIE_NAMING,
    get_setting_value,
)

logger = logging.getLogger(__name__)

NamingScheme = Literal["file", "folder"]


def normalize_naming_scheme(value: str) -> NamingScheme:
    """Map legacy ``movie_nfo`` and unknown values onto the current vocabulary."""
    return "folder" if value in {"folder", "movie_nfo"} else "file"


class LibraryPreferences(BaseModel):
    """Per-library sidecar naming and metadata language."""

    naming_scheme: NamingScheme = "file"
    language: str = "en-US"

    @field_validator("naming_scheme", mode="before")
    @classmethod
    def _normalize_legacy_naming(cls, value: object) -> object:
        if isinstance(value, str):
            return normalize_naming_scheme(value)
        return value


def library_prefs_key(library_id: int) -> str:
    """Return the `setting.key` used for a library's preferences."""
    return f"library_prefs:{library_id}"


async def _global_setting(session: AsyncSession, key: str, default: str) -> str:
    try:
        return await get_setting_value(session, key, default) or default
    except Exception:  # noqa: BLE001
        logger.warning("Stored setting %s is corrupt; using %s", key, default, exc_info=True)
        return default


async def get_library_prefs(session: AsyncSession, library_id: int) -> LibraryPreferences:
    """Load per-library preferences, falling back to global defaults when unset."""
    row = await session.get(Setting, library_prefs_key(library_id))
    if row is not None:
        try:
            return LibraryPreferences.model_validate_json(row.value_json)
        except Exception:  # noqa: BLE001
            logger.warning(
                "Stored library preferences are corrupt; falling back to defaults",
                exc_info=True,
            )

    language = await _global_setting(session, SETTING_LANGUAGE, "en-US")
    naming = await _global_setting(session, SETTING_MOVIE_NAMING, "file")
    return LibraryPreferences(
        naming_scheme=normalize_naming_scheme(naming),
        language=language,
    )


async def set_library_prefs(
    session: AsyncSession,
    library_id: int,
    prefs: LibraryPreferences,
) -> LibraryPreferences:
    """Persist per-library preferences in the `setting` table."""
    key = library_prefs_key(library_id)
    row = await session.get(Setting, key)
    payload = prefs.model_dump_json()
    if row is None:
        session.add(Setting(key=key, value_json=payload))
    else:
        row.value_json = payload
    await session.commit()
    return prefs
