"""Helpers for grouping media items by their on-disk folder structure."""

from pathlib import PurePosixPath

from metashelf.db.models import Item

UNFILED = "Unfiled"


def folder_group_name(rel_path: str) -> str:
    """Return the top-level folder name for a library-relative path."""
    path = PurePosixPath(rel_path)
    if len(path.parts) < 2:
        return UNFILED
    return path.parts[0]


def group_items_by_folder(items: list[Item]) -> list[tuple[str, list[Item]]]:
    """Partition items by top-level folder, preserving input order."""
    groups: dict[str, list[Item]] = {}
    for item in items:
        groups.setdefault(folder_group_name(item.rel_path), []).append(item)
    return sorted(groups.items(), key=lambda pair: pair[0].lower())
