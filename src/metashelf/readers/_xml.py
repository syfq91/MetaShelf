"""Shared XML scalar helpers for sidecar readers."""

from lxml import etree

from metashelf.domain.models import ActorCredit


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


def read_ratings(root: etree._Element) -> tuple[float | None, int | None]:
    """Read Kodi <ratings> (default rating preferred) with scalar fallback."""
    ratings = root.find("ratings")
    if ratings is not None:
        chosen = ratings.find("rating[@default='true']")
        if chosen is None:
            chosen = ratings.find("rating")
        if chosen is not None:
            return (
                float_or_none(element_text(chosen.find("value"))),
                int_or_none(element_text(chosen.find("votes"))),
            )
    return (
        float_or_none(element_text(root.find("rating"))),
        int_or_none(element_text(root.find("votes"))),
    )


def read_actors(root: etree._Element) -> list[ActorCredit]:
    """Read Kodi <actor> blocks with name, role, order, and thumb."""
    actors: list[ActorCredit] = []
    for actor_el in root.findall("actor"):
        name = element_text(actor_el.find("name"))
        if name:
            actors.append(
                ActorCredit(
                    name=name,
                    role=element_text(actor_el.find("role")),
                    order=int_or_none(element_text(actor_el.find("order"))),
                    thumb=element_text(actor_el.find("thumb")),
                )
            )
    return actors
