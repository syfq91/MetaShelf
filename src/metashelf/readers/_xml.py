"""Shared XML scalar helpers for sidecar readers."""

from lxml import etree


def element_text(el: etree._Element | None) -> str:
    """Return stripped text content of an element, or empty string."""
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def int_or_none(raw: str) -> int | None:
    """Parse an int, returning None for empty/invalid input."""
    try:
        return int(raw) if raw else None
    except ValueError:
        return None


def float_or_none(raw: str) -> float | None:
    """Parse a float, returning None for empty/invalid input."""
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def split_csv(raw: str) -> list[str]:
    """Split a comma-separated value into trimmed non-empty parts."""
    return [part.strip() for part in raw.split(",") if part.strip()]
