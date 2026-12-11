"""Official news from HoYoLAB: reveals, skill showcases and wish notices (mocked: tests never
touch the network). The posts are made up, in the shapes HoYoverse uses."""

import asyncio
import json
from datetime import UTC, datetime

import httpx
import pytest

from app.gamedata.catalog import BannerSpec, Catalog
from app.services.news import NewsStore, official_banners
from app.sources import hoyolab_news as hn

# A reveal: one fact per paragraph.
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
SHOWCASE = [
    'The "Song of Tests" Event Wish will be available after the Version 9.9 update on January 13. '
    'During this event, "The Example\'s Edge" Testa (Hydro) will receive a huge drop rate boost!'
]
GUARANTEE = (
    '※ This is for "{}." The wish guarantee count for "Character Event Wish" and "Character '
    'Event Wish-2" is shared.'
)


def notice(duration):
    fours = (
        '●During this event wish, the 4-star characters "A" Amber (Pyro), "L" Lan Yan (Anemo), '
        'and "B" Barbara (Hydro) will receive a huge drop-rate boost!'
    )
    return [
        'Event Wish "Song of Tests" - Boosted Drop Rate for "The Example\'s Edge" Testa (Hydro)!',
        "〓Event Wish Duration〓",
        duration,
        '● During this event wish, the event-exclusive 5-star character "The Example\'s Edge" '
        "Testa (Hydro) will receive a huge drop-rate boost!",
        fours,
        '● After this event wish ends, the 4-star character "A" Amber (Pyro) will be available '
        "in the standard wish.",
        GUARANTEE.format("Character Event Wish"),
        'Event Wish "Old Friends" - Boosted drop rate for "Old" Raiden Shogun (Electro)!',
        duration,
        fours,
        GUARANTEE.format("Character Event Wish-2"),
        'Event Wish "Epitome Invocation" - Boosted Drop Rates for Crimson Moon’s Semblance '
        "(Polearm) and Test of Time (Bow)!",
        duration,
        "● During this event wish, the event-exclusive 5-star weapons Crimson Moon's Semblance "
        "(Polearm) and Test of Time (Bow) will receive a huge drop-rate boost!",
        "● During the event, the event-exclusive 4-star weapons The Dockhand's Assistant (Sword), "
        "Wine and Song (Catalyst), as well as the 4-star weapons Rainslasher (Claymore) "
        "and The Bell (Claymore) will receive a huge drop rate boost!",
        'Event Wish "Past Days" - Chronicled Wish Now Available!',
        duration,
        '● During this event, the event-exclusive 5-star Characters "X" Varesa (Electro) will be '
        "available.",
        GUARANTEE.format("Chronicled Wish"),
    ]


NOW = 1_800_000_000  # 2027-01-15 08:00 UTC


def test_parse_reveal_keeps_only_the_facts():
    assert hn.parse_reveal(hn.lines(REVEAL)) == {
        "name": "Testa",
        "title": "The Example's Edge",
        "element": "Hydro",
    }
    assert hn.parse_reveal(hn.lines(STORY)) is None
    assert hn.parse_reveal(["◆Name: Nobody"]) is None  # no element: not a reveal
    assert (
        hn.parse_reveal(hn.lines("<p>◆Name: <script>x</script></p><p>◆ Vision: Pyro</p>")) is None
    )


def test_posts_whose_text_is_only_in_structured_content():
    """Many posts leave `content` as a language code and keep their text elsewhere."""
    ops = [{"insert": {"image": "https://x"}}, {"insert": "◆Name: Testa\n◆ Vision: "}]
    ops += [{"insert": "Cryo", "attributes": {"bold": True}}, {"insert": "\n"}]
    post = {"content": "en-us", "structured_content": json.dumps(ops)}
    assert hn.parse_reveal(hn.post_lines(post))["element"] == "Cryo"
    assert hn.post_lines({"content": "<p>a</p><p>b</p>", "structured_content": ""}) == ["a", "b"]
    assert hn.post_lines({"content": "<p>a</p>", "structured_content": "not json"}) == ["a"]


def test_post_topics():
    assert hn.topic("Version 9.9 Event Wishes Notice - Phase I") == "wishes"
    assert hn.topic('Character Skill Showcase — "The Example\'s Edge" Testa') == "showcase"
    assert hn.topic('Character Trailer - "Testa: Order" | Genshin Impact') is None
    assert hn.topic("Steel Sheathed in Courtly Poise") == "reveal"


def test_a_showcase_says_when_their_banner_opens():
    posted = datetime(2026, 12, 28, tzinfo=UTC)
    subject = 'Character Skill Showcase — "The Example\'s Edge" Testa'
    got = hn.parse_showcase(subject, SHOWCASE, posted)
    assert got == {
        "name": "Testa",
        "title": "The Example's Edge",
        "element": "Hydro",
        "rarity": 5,
        "banner": "Song of Tests",
        "opens": "2027-01-13",  # posted in December: January is next year
        "phase": 1,
    }
    later = ['The Character Event Wish "Song" will be available on June 9, 18:00 and "E" Testa '
             "(Hydro) will receive a huge drop-rate boost!"]  # fmt: skip
    got = hn.parse_showcase(subject, later, datetime(2026, 6, 2, tzinfo=UTC))
    assert (got["opens"], got["phase"], got["banner"]) == ("2026-06-09", 2, "Song")
    # New 4★s get an "Introduction and Skill Showcase", with no banner of their own.
    four = 'Character Introduction and Skill Showcase - "Fort" Valeriy'
    text = ["After the version update on November 4, Valeriy will also receive a huge boost!"]
    got = hn.parse_showcase(four, text, datetime(2026, 10, 28, tzinfo=UTC))
    assert (got["name"], got["rarity"], got["opens"]) == ("Valeriy", 4, "2026-11-04")


@pytest.mark.parametrize("dash", ["-", "–", "~", " — "])
def test_a_wish_notice_gives_each_banner(dash):
    rows = hn.parse_wishes(notice(f"2027/1/13 18:00{dash}2027/02/02 14:59"))
    assert [r["gacha_type"] for r in rows] == ["301", "400", "302"]  # Chronicled is left out
    first, second, weapons = rows
    assert first["name"] == "Song of Tests"
    assert first["featured5"] == ["Testa"] and second["featured5"] == ["Raiden Shogun"]
    assert first["featured4"] == ["Amber", "Lan Yan", "Barbara"]  # not "Amber" twice
    assert weapons["featured5"] == ["Crimson Moon's Semblance", "Test of Time"]
    assert weapons["featured4"] == ["The Dockhand's Assistant", "Wine and Song", "Rainslasher",
                                    "The Bell"]  # fmt: skip
    assert (first["start"], first["end"]) == ("2027-01-13 18:00:00", "2027-02-02 14:59:00")


def test_a_phase_one_notice_has_no_start_time():
    rows = hn.parse_wishes(notice("After the Version 9.9 update—2027/02/02 17:59"))
    assert rows[0]["start"] is None and rows[0]["end"] == "2027-02-02 17:59:00"
    assert hn.parse_wishes(["Event Wish news", "nothing here"]) == []
    assert hn.notice_of("Version 9.9 Event Wishes Notice - Phase II") == ("9.9", 2)
    assert hn.notice_of('Version "Luna VIII" Event Wishes Notice - Phase I') == (None, 1)


def spec(version, phase, kind, start, end, five):
    return BannerSpec(f"{version}-{phase}-{kind}", kind, version, phase, start, end, (five,))


def test_official_banners_fill_what_the_game_data_does_not_have_yet():
    tz8 = datetime.fromisoformat("2026-11-04 06:00:00+08:00")
    known = [
        spec("7.2", 1, "301", tz8, datetime(2026, 11, 24, 17, 59), "Mitya"),
        spec("7.2", 2, "301", datetime(2026, 11, 24, 18), datetime(2026, 12, 15, 14, 59), "Zibai"),
    ]
    notices = [
        {"version": None, "phase": None, "banners": hn.parse_wishes(notice(d))}
        for d in (
            "After the Version 7.3 update—2027/01/05 17:59",
            "2026/11/24 18:00-2026/12/15 14:59",  # the game data has this 301 already
        )
    ]
    got = {b.id: b for b in official_banners(known, notices)}
    first = got["7.3-1-301"]
    # Version updates are worldwide instants, 42 days apart.
    assert first.start == datetime.fromisoformat("2026-12-16 06:00:00+08:00")
    assert first.end == datetime(2027, 1, 5, 17, 59) and first.featured5 == ("Testa",)
    assert {"7.3-1-400", "7.3-1-302"} <= set(got)
    # This phase's 301 is known; its 400 and 302 aren't, so only those are added.
    assert "7.2-2-301" not in got and {"7.2-2-400", "7.2-2-302"} <= set(got)

    catalog = Catalog(banners=known).with_banners(official_banners(known, notices))
    assert len(catalog.banners) == len(known) + len(got)
    now = datetime(2026, 12, 20)
    live = [b.featured5[0] for b in catalog.for_region(8).active(hn_track(), now)]
    assert sorted(live) == ["Raiden Shogun", "Testa"]
    # A notice's own version wins over ours (6.7 was followed by 7.0).
    named = [{**notices[0], "version": "8.0", "phase": 1}]
    ids = {b.id for b in official_banners(known, named)}
    assert ids == {"8.0-1-301", "8.0-1-400", "8.0-1-302"}
    # Once the game data has them, nothing is added.
    assert official_banners(catalog.banners, notices) == []


def hn_track():
    from app.pity.config import Track

    return Track.CHARACTER


class FakeNews:
    def __init__(self):
        self.listed = [
            {"post_id": "3", "subject": "Into the Test Suite", "created_at": NOW - 100},
            {"post_id": "2", "subject": "Character Trailer - Testa", "created_at": NOW - 200},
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
            items = [{"post": p} for p in self.listed]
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


def html(*rows):
    return "".join(f"<p>{r}</p>" for r in rows)


def test_news_is_read_once_and_cached(news, tmp_path):
    now = [NOW]
    path = tmp_path / "news.json"

    async def run():
        s = store(news, path, now)
        assert s.reveals() == []  # nothing read yet: never waits
        await s.refresh()
        (r,) = s.reveals()
        assert r["name"] == "Testa" and r["element"] == "Hydro" and r["opens"] is None
        assert r["url"] == "https://www.hoyolab.com/article/3" and r["revealed_at"].endswith("Z")
        assert sorted(news.opened) == ["1", "3"]  # the trailer was never opened
        assert "biography" not in path.read_text(encoding="utf-8")  # only the facts are kept

        # A new process reads the disk copy without asking HoYoLAB, and keeps it if HoYoLAB
        # is down.
        news.down = True
        again = store(news, path, now)
        assert [r["name"] for r in again.reveals()] == ["Testa"]
        with pytest.raises(hn.SourceError):
            await again.refresh()
        assert [r["name"] for r in again.reveals()] == ["Testa"]

        # Later: a showcase says when they arrive, a notice gives the banners; posts already
        # read aren't opened again.
        news.down = False
        news.opened.clear()
        news.listed[:0] = [
            {"post_id": "5", "subject": "Version 9.9 Event Wishes Notice - Phase I",
             "created_at": NOW + 60},
            {"post_id": "4", "subject": 'Character Skill Showcase — "The Example\'s Edge" Testa',
             "created_at": NOW + 50},
        ]  # fmt: skip
        news.posts["4"] = html(*SHOWCASE)
        news.posts["5"] = html(*notice("2027/01/20 18:00-2027/02/10 14:59"))
        await again.refresh()
        assert sorted(news.opened) == ["4", "5"]
        (r,) = again.reveals()  # one person, both posts' facts
        assert (r["opens"], r["phase"], r["rarity"]) == ("2027-01-13", 1, 5)
        assert r["url"].endswith("/4")  # the newest post about them
        assert [b["gacha_type"] for b in again.notices()[0]["banners"]] == ["301", "400", "302"]

    asyncio.run(run())


def test_an_older_cache_format_is_read_again(news, tmp_path):
    path = tmp_path / "news.json"
    path.write_text(json.dumps({"fetched": NOW, "posts": {"3": None}}), encoding="utf-8")

    async def run():
        s = store(news, path, [NOW])
        assert s.reveals() == []
        await s.refresh()
        assert [r["name"] for r in s.reveals()] == ["Testa"]

    asyncio.run(run())
