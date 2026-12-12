"""Async wrappers for blocking filesystem operations."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path


async def resolve_path(path: str | Path) -> Path:
    """Resolve a path off the event loop."""
    return await asyncio.to_thread(Path(path).resolve)


async def path_exists(path: str | Path) -> bool:
    """Check path existence off the event loop."""
    return await asyncio.to_thread(Path(path).exists)


async def path_is_dir(path: str | Path) -> bool:
    """Check that a path is a directory off the event loop."""
    return await asyncio.to_thread(Path(path).is_dir)


async def collect_files(root: Path, predicate: Callable[[Path], bool]) -> list[Path]:
    """Recursively collect matching files off the event loop."""

    def _collect() -> list[Path]:
        return sorted(p for p in root.rglob("*") if p.is_file() and predicate(p))

    return await asyncio.to_thread(_collect)
