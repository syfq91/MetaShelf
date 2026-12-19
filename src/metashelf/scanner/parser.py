"""Filename parsing using guessit."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from guessit import guessit


@dataclass
class ParsedMovieName:
    """Parsed movie title and year from filename/folder."""

    title: str
    year: int | None = None


def parse_movie_filename(rel_path: str) -> ParsedMovieName:
    """Parse a movie relative path into title and optional year using guessit."""
    p = Path(rel_path)
    result: dict[str, Any] = dict(guessit(p.name, {"type": "movie"}))
    raw_title = result.get("title")
    raw_year = result.get("year")

    # Fallback to parent folder if filename didn't yield a title or year
    if (not raw_title or not raw_year) and p.parent.name:
        folder_result: dict[str, Any] = dict(guessit(p.parent.name, {"type": "movie"}))
        if not raw_title:
            raw_title = folder_result.get("title")
        if not raw_year:
            raw_year = folder_result.get("year")

    title = str(raw_title).strip() if raw_title else p.stem
    year = int(raw_year) if isinstance(raw_year, int) else None
    return ParsedMovieName(title=title, year=year)


@dataclass
class ParsedEpisodeName:
    """Parsed TV episode metadata from filename and folder structure."""

    show_title: str
    season: int
    episodes: list[int]
    year: int | None = None


def parse_show_folder_name(folder_name: str) -> ParsedMovieName:
    """Parse a TV show folder name (e.g. 'Breaking Bad (2008)') into title and year."""
    result: dict[str, Any] = dict(guessit(folder_name, {"type": "episode"}))
    raw_title = result.get("title")
    raw_year = result.get("year")
    title = str(raw_title).strip() if raw_title else folder_name.strip()
    year = int(raw_year) if isinstance(raw_year, int) else None
    return ParsedMovieName(title=title, year=year)


def parse_tv_episode_filename(rel_path: str) -> ParsedEpisodeName:
    """Parse a TV episode relative path into show title, season, and episode numbers."""
    p = Path(rel_path)
    result: dict[str, Any] = dict(guessit(rel_path, {"type": "episode"}))

    # Show title: prefer top-level folder in rel_path if present, else guessit title
    parts = p.parts
    raw_title = result.get("title")
    raw_year = result.get("year")
    if len(parts) >= 2:
        folder_parsed = parse_show_folder_name(parts[0])
        show_title = folder_parsed.title
        if raw_year is None:
            raw_year = folder_parsed.year
        # If guessit found a more specific title (e.g. "The Office US"), keep if folder is generic
        if raw_title and str(raw_title).strip().lower().startswith(show_title.lower()):
            show_title = str(raw_title).strip()
    else:
        show_title = str(raw_title).strip() if raw_title else p.stem

    raw_season = result.get("season")
    if isinstance(raw_season, int):
        season = raw_season
    elif any("special" in part.lower() for part in parts[:-1]):
        season = 0
    else:
        season = 1

    raw_ep = result.get("episode")
    if isinstance(raw_ep, list):
        episodes = [int(e) for e in raw_ep if isinstance(e, int)]
    elif isinstance(raw_ep, int):
        episodes = [raw_ep]
    else:
        episodes = [1]

    if not episodes:
        episodes = [1]

    year = int(raw_year) if isinstance(raw_year, int) else None
    return ParsedEpisodeName(
        show_title=show_title,
        season=season,
        episodes=sorted(episodes),
        year=year,
    )


@dataclass
class ParsedComicName:
    """Parsed comic series, issue number, volume, year, and format hint."""

    series: str
    number: str = ""
    volume: int | None = None
    year: int | None = None
    format: str = ""


_COMIC_YEAR_RE = re.compile(r"[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]")
_COMIC_BARE_YEAR_END_RE = re.compile(r"\s((?:19|20)\d{2})\s*$")
_COMIC_VOL_RE = re.compile(r"\b(?:vol\.?|volume|v)\s*[-_. ]?\s*(\d+)\b", re.IGNORECASE)
_COMIC_RANGE_RE = re.compile(r"#?\b(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)\b")
_COMIC_HASH_ISSUE_RE = re.compile(r"#(\d+(?:\.\d+)?[A-Za-z]{0,2})(?![\d.])")
_COMIC_KEYWORD_ISSUE_RE = re.compile(
    r"\b(?:no\.?|issue|iss)\s*(\d+(?:\.\d+)?[A-Za-z]{0,2})(?![\d.])", re.IGNORECASE
)
_COMIC_NUM_ISSUE_RE = re.compile(r"\b(\d+(?:\.\d+)?[A-Za-z]?)\s*$")
_COMIC_LEADING_TAG_RE = re.compile(r"^\s*(?:\[[^\]]*\]|(?!\((?:19|20)\d{2}\))\([^)]*\))\s*")
_COMIC_TRAILING_TAG_RE = re.compile(r"\s*(?:\([^)]*\)|\[[^\]]*\])\s*$")
_COMIC_FORMAT_RE = re.compile(r"\b(TPB|HC|OGN)\b", re.IGNORECASE)
_COMIC_FORMAT_LABELS = {
    "TPB": "Trade Paperback",
    "HC": "Hard Cover",
    "OGN": "Original Graphic Novel",
}
_ISSUE_SUFFIX_RE = re.compile(r"^(\d+)(?:\.(\d+))?([A-Za-z]{0,2})$")


def _normalize_issue_num(raw: str) -> str:
    m = _ISSUE_SUFFIX_RE.match(raw.strip())
    if not m:
        return raw.strip()
    base = str(int(m.group(1)))
    if m.group(2):
        base = f"{base}.{m.group(2)}"
    return base + (m.group(3).upper() if m.group(3) else "")


def _remove_span(stem: str, start: int, end: int) -> str:
    return re.sub(r"\s+", " ", (stem[:start] + " " + stem[end:])).strip()


def parse_comic_filename(rel_path: str) -> ParsedComicName:
    """Parse series, issue number, volume, year, and format from a CBZ relative path.

    Handles ComicTagger-style filename forms beyond the basics: bracketed
    years, ``Vol.``/``Volume`` spellings, issue ranges (no single issue),
    ``No.``/``Issue`` keywords, letter-suffixed issues (``12AU``), leading
    release-group tags, and format tokens (TPB/HC/OGN).
    """
    p = Path(rel_path)
    stem = re.sub(r"_+", " ", p.stem)

    # Leading release tags like "[Group] Series ..." (but keep "(2016)").
    while True:
        m_tag = _COMIC_LEADING_TAG_RE.match(stem)
        if not m_tag or m_tag.end() == 0:
            break
        stem = stem[m_tag.end() :].strip()

    year: int | None = None
    m_year = _COMIC_YEAR_RE.search(stem)
    if m_year:
        year = int(m_year.group(1))
        stem = _remove_span(stem, m_year.start(), m_year.end())

    volume: int | None = None
    m_vol = _COMIC_VOL_RE.search(stem)
    if m_vol:
        volume = int(m_vol.group(1))
        stem = _remove_span(stem, m_vol.start(), m_vol.end())

    number = ""
    m_range = _COMIC_RANGE_RE.search(stem)
    if m_range:
        # Issue range (#1-5): a collection, not a single issue — strip the
        # token so the series name stays clean and matching stays manual.
        stem = _remove_span(stem, m_range.start(), m_range.end())
    else:
        m_hash = _COMIC_HASH_ISSUE_RE.search(stem)
        m_kw = None if m_hash else _COMIC_KEYWORD_ISSUE_RE.search(stem)
        m_issue = m_hash or m_kw
        if m_issue:
            number = _normalize_issue_num(m_issue.group(1))
            stem = stem[: m_issue.start()].strip()
        else:
            # Bare trailing year ("Series #1 2016" handled above; here
            # "Series 2016" with no issue at all stays a series name,
            # while "Series 001 2016" yields issue 001 + year 2016).
            m_bare = _COMIC_BARE_YEAR_END_RE.search(stem)
            if m_bare and re.search(r"\d", stem[: m_bare.start()]):
                if year is None:
                    year = int(m_bare.group(1))
                stem = stem[: m_bare.start()].strip()
            m_num = _COMIC_NUM_ISSUE_RE.search(stem)
            if m_num:
                number = _normalize_issue_num(m_num.group(1))
                stem = stem[: m_num.start()].strip()

    fmt = ""
    m_fmt = _COMIC_FORMAT_RE.search(stem)
    if m_fmt and stem.strip().upper() != m_fmt.group(1):
        fmt = _COMIC_FORMAT_LABELS[m_fmt.group(1).upper()]
        stem = _remove_span(stem, m_fmt.start(), m_fmt.end())

    while True:
        m_trail = _COMIC_TRAILING_TAG_RE.search(stem)
        if not m_trail:
            break
        stem = stem[: m_trail.start()].strip()

    series = re.sub(r"\s+", " ", stem).strip(" -_.")
    if not series and len(p.parts) >= 2:
        series = _COMIC_YEAR_RE.sub("", p.parts[0]).strip(" -_.")
    return ParsedComicName(series=series, number=number, volume=volume, year=year, format=fmt)
