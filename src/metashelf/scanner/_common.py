"""Shared scanner constants and helpers."""

from dataclasses import dataclass
from pathlib import Path


@dataclass
class ScanStats:
    """Counts from a library scan run."""

    added: int = 0
    updated: int = 0
    skipped: int = 0


VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".mov", ".m4v", ".wmv", ".ts", ".webm"}
IGNORED_FILENAMES = {"sample", "trailer"}


def is_ignored_video(path: Path) -> bool:
    """Return True for sample/trailer files that should not be indexed."""
    stem_lower = path.stem.lower()
    return any(tok == stem_lower or stem_lower.endswith(f"-{tok}") for tok in IGNORED_FILENAMES)
