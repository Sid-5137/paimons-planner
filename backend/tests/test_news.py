"""Official character reveals from HoYoLAB's news (mocked: tests never touch the network)."""

import asyncio
import json

import httpx
import pytest

from app.services.news import NewsStore
from app.sources import hoyolab_news as hn

# A made-up reveal in the shape HoYoverse uses: one fact per paragraph.
REVEAL = (
    '<p class="ql-align-center">"A line someone says about her." — a friend</p>'
    '<p class="ql-align-center"><strong style="color: rgb(1, 2, 3);">◆Name: Testa</strong></p>'
    "<p><strong>◆Title: The Example&#39;s Edge</strong></p>"
    "<p><strong>◆Keeper of the Test Suite</strong></p>"
    "<p><strong>◆ Gnosis: Hydro</strong></p>"
    "<p><strong>◆Constellation: Exemplum</strong></p>"
    "<p>A short biography follows, which we never keep.</p>"
)
STORY = "<p>Here are some observations from a newly hired researcher.</p>"
NOW = 1_800_000_000


def test_parse_reveal_keeps_only_the_facts():
    assert hn.parse_reveal(REVEAL) == {
        "name": "Testa",
        "title": "The Example's Edge",
        "element": "Hydro",
    }
    assert hn.parse_reveal(STORY) is None
    assert hn.parse_reveal("<p>◆Name: Nobody</p>") is None  # no element: not a reveal
    assert hn.parse_reveal("<p>◆Name: <script>x</script></p><p>◆ Vision: Pyro</p>") is None


def test_obvious_non_reveals_are_never_opened():
    assert not hn.might_be_reveal("Version 9.9 Event Wishes Notice - Phase I")
    assert not hn.might_be_reveal('Character Trailer - "Testa: Order" | Genshin Impact')
    assert hn.might_be_reveal("Steel Sheathed in Courtly Poise")


class FakeNews:
    def __init__(self):
        self.listed = [
            {"post_id": "3", "subject": "Into the Test Suite", "created_at": NOW - 100},
            {"post_id": "2", "subject": "Version 9.9 Event Wishes Notice", "created_at": NOW - 200},
            {"post_id": "1", "subject": "Observations on a Researcher", "created_at": NOW - 300},
        ]
        self.posts = {"3": REVEAL, "1": STORY, "2": "<p>◆Name: Wrong</p><p>◆ Vision: Geo</p>"}
        self.opened: list[str] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503)
        assert request.headers["x-rpc-language"] == "en-us"
        if request.url.path.endswith("/getNewsList"):
            assert request.url.params["gids"] == "2" and request.url.params["type"] == "3"
            items = [{"post": {**p, "created_at": p["created_at"]}} for p in self.listed]
            return httpx.Response(
                200, json={"retcode": 0, "data": {"list": items, "is_last": True}}
            )
        pid = request.url.params["post_id"]
        self.opened.append(pid)
        content = self.posts[pid]
        return httpx.Response(
            200, json={"retcode": 0, "data": {"post": {"post": {"content": content}}}}
        )


@pytest.fixture
def news():
    return FakeNews()


def store(fake, path, now):
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    return NewsStore(http, path, clock=lambda: now[0], post_delay=0)


def test_reveals_are_read_once_cached_and_refreshed(news, tmp_path):
    now = [NOW]
    path = tmp_path / "news.json"

    async def run():
        s = store(news, path, now)
        first = await s.reveals()
        assert [r["name"] for r in first] == ["Testa"]
        r = first[0]
        assert r["element"] == "Hydro" and r["url"] == "https://www.hoyolab.com/article/3"
        assert r["revealed_at"].endswith("Z")
        assert sorted(news.opened) == ["1", "3"]  # the wish notice was never opened
        assert "biography" not in path.read_text(encoding="utf-8")  # only the facts are kept

        # A new process reads the disk copy without asking HoYoLAB.
        news.down = True
        again = store(news, path, now)
        assert [r["name"] for r in await again.reveals()] == ["Testa"]

        # Six hours on: the old list is served at once and refreshed in the background;
        # posts already read aren't opened again.
        news.down = False
        news.opened.clear()
        news.listed.insert(
            0, {"post_id": "4", "subject": "Another Bright Morning", "created_at": NOW + 50}
        )
        news.posts["4"] = REVEAL.replace("Testa", "Probe").replace("Hydro", "Cryo")
        now[0] = NOW + 7 * 3600
        assert [r["name"] for r in await again.reveals()] == ["Testa"]
        await asyncio.gather(*again._background)
        assert news.opened == ["4"]
        assert [r["name"] for r in await again.reveals()] == ["Probe", "Testa"]
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert saved["posts"]["2"] is None

    asyncio.run(run())


def test_hoyolab_down_on_first_use_gives_an_empty_list(news, tmp_path):
    news.down = True

    async def run():
        assert await store(news, tmp_path / "news.json", [NOW]).reveals() == []

    asyncio.run(run())
