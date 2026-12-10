"""Tests for Comic Vine provider (written before implementation)."""

from pathlib import Path

import httpx
import pytest
import respx

from metashelf.domain.models import ComicMetadata
from metashelf.providers.base import MissingApiKeyError, SearchQuery
from metashelf.providers.comicvine import ComicVineProvider
from metashelf.providers.rate_limit import AsyncRateLimiter

FIXTURES = Path(__file__).parent / "fixtures" / "comicvine"


async def test_comicvine_missing_key_raises() -> None:
    async with httpx.AsyncClient() as client:
        cv = ComicVineProvider(api_key="", http_client=client)
        with pytest.raises(MissingApiKeyError):
            await cv.search("comic", SearchQuery(title="Batman"))


@respx.mock
async def test_comicvine_volume_search_issues_and_fetch() -> None:
    vol_route = respx.get("https://comicvine.gamespot.com/api/search/").mock(
        return_value=httpx.Response(
            200, text=(FIXTURES / "search_volume_batman.json").read_text(encoding="utf-8")
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issues/").mock(
        return_value=httpx.Response(
            200, text=(FIXTURES / "volume_91273_issues.json").read_text(encoding="utf-8")
        )
    )
    respx.get("https://comicvine.gamespot.com/api/issue/4000-532724/").mock(
        return_value=httpx.Response(
            200, text=(FIXTURES / "issue_532724.json").read_text(encoding="utf-8")
        )
    )

    async with httpx.AsyncClient() as client:
        cv = ComicVineProvider(
            api_key="cv-key",
            http_client=client,
            rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
        )
        vols = await cv.search("comic", SearchQuery(title="Batman", year=2016))
        assert len(vols) == 1
        assert vols[0].provider_id == "91273"
        assert vols[0].extra["publisher"] == "DC Comics"
        assert "MetaShelf/" in vol_route.calls[0].request.headers["user-agent"]

        issues = await cv.list_volume_issues("91273")
        assert len(issues) == 2
        assert issues[0].number == "1"

        issue = await cv.fetch("comic", "532724", "en")
        assert isinstance(issue, ComicMetadata)
        assert issue.series == "Batman"
        assert issue.title == "I Am Gotham, Part 1"
        assert issue.writers == ["Tom King"]
        assert "David Finch" in issue.pencillers
        assert "Matt Banning" in issue.inkers
        assert "Jordie Bellaire" in issue.colorists

        arts = await cv.artwork("comic", "532724")
        assert len(arts) == 1
        assert arts[0].type == "cover"


@respx.mock
async def test_comicvine_fetch_maps_credits_and_volume_fields() -> None:
    payload = {
        "status_code": 1,
        "results": {
            "id": 999,
            "name": "Some Issue",
            "issue_number": "7",
            "cover_date": "2021-03-04 00:00:00",
            "description": "<p>Desc</p>",
            "site_detail_url": "https://comicvine.gamespot.com/x/4000-999/",
            "person_credits": [{"name": "Ann Writer", "role": "writer, cover"}],
            "character_credits": [{"name": "Batman"}, {"name": "Robin"}],
            "team_credits": [{"name": "Justice League"}],
            "location_credits": [{"name": "Gotham City"}],
            "story_arc_credits": [{"name": "Arc One"}, {"name": "Arc Two"}],
            "associated_images": [{"original_url": "https://img.example.com/variant.jpg"}],
            "image": {"super_url": "https://img.example.com/main.jpg"},
            "volume": {
                "id": 55,
                "name": "Batman",
                "count_of_issues": 143,
                "format": "Comic",
                "publisher": {"name": "DC Comics"},
            },
        },
    }
    respx.get("https://comicvine.gamespot.com/api/issue/4000-999/").mock(
        return_value=httpx.Response(200, json=payload)
    )
    async with httpx.AsyncClient() as client:
        cv = ComicVineProvider(
            api_key="cv-key",
            http_client=client,
            rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
        )
        issue = await cv.fetch("comic", "999", "en")
        assert isinstance(issue, ComicMetadata)
        assert issue.characters == ["Batman", "Robin"]
        assert issue.teams == ["Justice League"]
        assert issue.locations == ["Gotham City"]
        assert issue.story_arc == "Arc One, Arc Two"
        assert issue.count == 143
        assert issue.format == "Comic"
        assert issue.publisher == "DC Comics"
        assert (issue.year, issue.month, issue.day) == (2021, 3, 4)

        arts = await cv.artwork("comic", "999")
        assert [a.url for a in arts] == [
            "https://img.example.com/main.jpg",
            "https://img.example.com/variant.jpg",
        ]


@respx.mock
async def test_comicvine_list_volume_issues_paginates() -> None:
    def make_page(start: int, count: int, total: int) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status_code": 1,
                "number_of_total_results": total,
                "results": [
                    {"id": start + i, "issue_number": str(start + i), "name": "", "cover_date": ""}
                    for i in range(count)
                ],
            },
        )

    route = respx.get("https://comicvine.gamespot.com/api/issues/")
    route.side_effect = [make_page(1, 100, 101), make_page(101, 1, 101)]

    async with httpx.AsyncClient() as client:
        cv = ComicVineProvider(
            api_key="cv-key",
            http_client=client,
            rate_limiter=AsyncRateLimiter(calls_per_second=100.0),
        )
        issues = await cv.list_volume_issues("91273")
        assert len(issues) == 101
        assert issues[-1].number == "101"
        assert route.calls[1].request.url.params["offset"] == "100"
