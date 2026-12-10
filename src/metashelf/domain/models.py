"""Canonical Pydantic domain models."""

from enum import StrEnum

from pydantic import BaseModel, Field


class LibraryType(StrEnum):
    MOVIE = "movie"
    TV = "tv"
    MUSIC = "music"
    EBOOK = "ebook"
    COMIC = "comic"


class ItemKind(StrEnum):
    MOVIE = "movie"
    SHOW = "show"
    SEASON = "season"
    EPISODE = "episode"
    ARTIST = "artist"
    ALBUM = "album"
    TRACK = "track"
    EBOOK = "ebook"
    COMIC = "comic"


class ItemState(StrEnum):
    UNMATCHED = "unmatched"
    MATCHED = "matched"
    COMPLETE = "complete"
    DIRTY = "dirty"
    ERROR = "error"


class JobType(StrEnum):
    SCAN_LIBRARY = "scan_library"
    AUTO_MATCH = "auto_match"
    FETCH_SHOW_EPISODES = "fetch_show_episodes"
    FETCH_SUBTITLES = "fetch_subtitles"
    FETCH_LYRICS = "fetch_lyrics"


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ArtworkType(StrEnum):
    POSTER = "poster"
    FANART = "fanart"
    BANNER = "banner"
    THUMB = "thumb"
    COVER = "cover"
    LOGO = "logo"


class ActorCredit(BaseModel):
    """Cast member credit."""

    name: str
    role: str = ""
    order: int | None = None
    thumb: str = ""


class MovieMetadata(BaseModel):
    """Canonical normalized metadata for a movie."""

    title: str = ""
    original_title: str = ""
    sort_title: str = ""
    year: int | None = None
    premiered: str = ""  # YYYY-MM-DD
    tagline: str = ""
    plot: str = ""
    outline: str = ""
    runtime: int | None = None  # minutes
    mpaa: str = ""
    rating: float | None = None
    votes: int | None = None
    imdb_id: str = ""
    tmdb_id: str = ""
    genres: list[str] = Field(default_factory=list)
    studios: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    directors: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    actors: list[ActorCredit] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    collection: str = ""
    trailer: str = ""


class ShowMetadata(BaseModel):
    """Canonical normalized metadata for a TV show."""

    title: str = ""
    original_title: str = ""
    sort_title: str = ""
    year: int | None = None
    premiered: str = ""  # YYYY-MM-DD
    status: str = ""  # Continuing, Ended
    tagline: str = ""
    plot: str = ""
    outline: str = ""
    mpaa: str = ""
    rating: float | None = None
    votes: int | None = None
    tmdb_id: str = ""
    tvdb_id: str = ""
    imdb_id: str = ""
    genres: list[str] = Field(default_factory=list)
    studios: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    actors: list[ActorCredit] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class SeasonMetadata(BaseModel):
    """Canonical normalized metadata for a TV season."""

    season_number: int
    title: str = ""
    plot: str = ""
    premiered: str = ""
    tmdb_id: str = ""


class EpisodeMetadata(BaseModel):
    """Canonical normalized metadata for a TV episode (supports multi-episode files)."""

    title: str = ""
    show_title: str = ""
    season: int = 1
    episode: int = 1
    episodes: list[int] = Field(default_factory=list)  # e.g. [1, 2] for S01E01E02
    aired: str = ""  # YYYY-MM-DD
    plot: str = ""
    runtime: int | None = None
    rating: float | None = None
    votes: int | None = None
    tmdb_id: str = ""
    tvdb_id: str = ""
    imdb_id: str = ""
    directors: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    actors: list[ActorCredit] = Field(default_factory=list)
    thumb_url: str = ""


class TrackInfo(BaseModel):
    """Track entry inside an album."""

    position: int = 1
    disc: int = 1
    title: str = ""
    duration_ms: int | None = None


class ArtistMetadata(BaseModel):
    """Canonical normalized metadata for a music artist."""

    name: str = ""
    sort_name: str = ""
    musicbrainz_artist_id: str = ""
    artist_type: str = ""  # Group, Person, etc.
    gender: str = ""
    disambiguation: str = ""
    born: str = ""
    formed: str = ""
    died: str = ""
    disbanded: str = ""
    years_active: str = ""
    biography: str = ""
    genres: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    moods: list[str] = Field(default_factory=list)


class AlbumMetadata(BaseModel):
    """Canonical normalized metadata for a music album."""

    title: str = ""
    artist: str = ""
    musicbrainz_artist_id: str = ""
    musicbrainz_album_id: str = ""
    musicbrainz_release_group_id: str = ""
    year: int | None = None
    release_date: str = ""
    label: str = ""
    release_type: str = ""  # Album, Single, EP
    compilation: bool = False
    boxset: bool = False
    review: str = ""
    rating: float | None = None
    genres: list[str] = Field(default_factory=list)
    styles: list[str] = Field(default_factory=list)
    moods: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    tracks: list[TrackInfo] = Field(default_factory=list)


class TrackMetadata(BaseModel):
    """Canonical normalized metadata for an audio track."""

    title: str = ""
    artist: str = ""
    album: str = ""
    track_number: int = 1
    disc_number: int = 1
    duration_ms: int | None = None
    year: int | None = None
    musicbrainz_recording_id: str = ""


class EbookMetadata(BaseModel):
    """Canonical normalized metadata for an ebook (EPUB/OPF)."""

    title: str = ""
    authors: list[str] = Field(default_factory=list)
    isbn: str = ""
    publisher: str = ""
    published_date: str = ""  # YYYY or YYYY-MM-DD
    year: int | None = None
    language: str = "en"
    description: str = ""
    subjects: list[str] = Field(default_factory=list)
    series: str = ""
    series_index: str = ""
    openlibrary_id: str = ""
    googlebooks_id: str = ""


class YesNo(StrEnum):
    """ComicInfo `YesNo` enumeration (BlackAndWhite)."""

    UNKNOWN = "Unknown"
    NO = "No"
    YES = "Yes"


class Manga(StrEnum):
    """ComicInfo `Manga` enumeration."""

    UNKNOWN = "Unknown"
    NO = "No"
    YES = "Yes"
    YES_AND_RIGHT_TO_LEFT = "YesAndRightToLeft"


class AgeRating(StrEnum):
    """ComicInfo `AgeRating` enumeration (v2.0)."""

    UNKNOWN = "Unknown"
    ADULTS_ONLY_18_PLUS = "Adults Only 18+"
    EARLY_CHILDHOOD = "Early Childhood"
    EVERYONE = "Everyone"
    EVERYONE_10_PLUS = "Everyone 10+"
    G = "G"
    KIDS_TO_ADULTS = "Kids to Adults"
    M = "M"
    MA15_PLUS = "MA15+"
    MATURE_17_PLUS = "Mature 17+"
    PG = "PG"
    R18_PLUS = "R18+"
    RATING_PENDING = "Rating Pending"
    TEEN = "Teen"
    X18_PLUS = "X18+"


class ComicPageType(StrEnum):
    """ComicInfo `ComicPageType` enumeration (page attributes)."""

    FRONT_COVER = "FrontCover"
    INNER_COVER = "InnerCover"
    ROUNDUP = "Roundup"
    STORY = "Story"
    ADVERTISEMENT = "Advertisement"
    EDITORIAL = "Editorial"
    LETTERS = "Letters"
    PREVIEW = "Preview"
    BACK_COVER = "BackCover"
    OTHER = "Other"
    DELETED = "Deleted"


class ComicPageInfo(BaseModel):
    """One `<Page>` entry inside ComicInfo `<Pages>` (v2.0)."""

    image: int
    types: list[ComicPageType] = Field(default_factory=lambda: [ComicPageType.STORY])
    double_page: bool = False
    image_size: int = 0
    key: str = ""
    bookmark: str = ""
    image_width: int | None = None
    image_height: int | None = None


class ComicMetadata(BaseModel):
    """Canonical normalized metadata for a comic issue (CBZ / ComicInfo.xml v2.0)."""

    title: str = ""
    series: str = ""
    number: str = ""  # Issue number string (e.g. "1", "1.5")
    count: int | None = None
    volume: int | None = None
    alternate_series: str = ""
    alternate_number: str = ""
    alternate_count: int | None = None
    summary: str = ""
    notes: str = ""
    year: int | None = None
    month: int | None = None
    day: int | None = None
    writers: list[str] = Field(default_factory=list)
    artists: list[str] = Field(default_factory=list)  # Penciller / Inker / CoverArtist
    pencillers: list[str] = Field(default_factory=list)
    inkers: list[str] = Field(default_factory=list)
    colorists: list[str] = Field(default_factory=list)
    letterers: list[str] = Field(default_factory=list)
    cover_artists: list[str] = Field(default_factory=list)
    editors: list[str] = Field(default_factory=list)
    publisher: str = ""
    imprint: str = ""
    genres: list[str] = Field(default_factory=list)
    web: str = ""
    page_count: int | None = None
    language_iso: str = ""
    format: str = ""
    black_and_white: YesNo = YesNo.UNKNOWN
    manga: Manga = Manga.UNKNOWN
    characters: list[str] = Field(default_factory=list)
    teams: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    scan_information: str = ""
    story_arc: str = ""
    series_group: str = ""
    age_rating: AgeRating = AgeRating.UNKNOWN
    pages: list[ComicPageInfo] = Field(default_factory=list)
    community_rating: float | None = Field(default=None, ge=0, le=5)
    main_character_or_team: str = ""
    review: str = ""
    comicvine_volume_id: str = ""
    comicvine_issue_id: str = ""


NormalizedMetadata = (
    MovieMetadata
    | ShowMetadata
    | SeasonMetadata
    | EpisodeMetadata
    | ArtistMetadata
    | AlbumMetadata
    | TrackMetadata
    | EbookMetadata
    | ComicMetadata
)
