"""What to pull: the banner's 5★ and 4★s rated for your teams, against what's coming."""

from datetime import datetime

import pytest
from fake_hoyo import UID
from test_linking import ROSTER, linked_client  # noqa: F401  (fixture)

from app.api import banners, pulls, teams
from app.pity.planner import CharacterStart, character_curve
from app.sources import hoyolab

# Inside 7.1 phase 2 in the repo's data: Skirk, with Candace, Mika and Dahlia.
NOW = datetime(2026, 10, 20, 12, 0)
COOKIES = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"


class FakeNews:
    def __init__(self, reveals):
        self.list = reveals

    async def reveals(self):
        return self.list


REVEALS = [
    {
        "name": "Testa",
        "title": "The Example's Edge",
        "element": "Hydro",
        "revealed_at": "2026-10-19T00:00:00Z",
        "url": "https://www.hoyolab.com/article/3",
    },
    # Already in the game data: never "coming".
    {"name": "Skirk", "title": "", "element": "Cryo", "revealed_at": "", "url": ""},
]


@pytest.fixture
def at_skirk(linked_client, monkeypatch):  # noqa: F811
    for module in (teams, pulls, banners):
        monkeypatch.setattr(module, "server_now", lambda region: NOW)
    people = [("10000089", "Furina", "Hydro"), ("10000032", "Bennett", "Pyro")]
    people += [("10000023", "Xiangling", "Pyro"), ("10000047", "Kaedehara Kazuha", "Anemo")]
    people += [("10000025", "Xingqiu", "Hydro")]
    roster = [{**ROSTER[0], "id": i, "name": n, "element": e} for i, n, e in people]

    async def fetch(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", fetch)
    c = linked_client
    c.app.state.news_store = FakeNews(REVEALS)
    return c


def _link(c, sync=True):
    link = c.post("/api/link/cookies", json={"cookies": COOKIES}).json()["link"]
    if sync:
        c.post(f"/api/link/{link['id']}/sync")


def test_banner_four_stars_are_rated_too(at_skirk):
    c = at_skirk
    _link(c)
    body = c.get(f"/api/accounts/{UID}/teams").json()
    rated = {a["name"]: a for a in body["current_banner"]}
    assert {"Skirk", "Candace", "Mika", "Dahlia"} <= set(rated)
    assert rated["Skirk"]["rarity"] == 5 and rated["Mika"]["rarity"] == 4
    assert body["current_banner"][0]["name"] == "Skirk"  # the 5★ first
    everyone = body["banner_all"]
    assert {"Skirk", "Candace", "Mika", "Dahlia"} <= set(everyone["names"])  # + a rerun
    assert set(everyone["used"]) <= set(everyone["names"])
    assert everyone["delta"] >= max(a["delta"] for a in body["current_banner"])
    assert all(a["rarity"] == 5 for a in body["best_additions"])


def test_pull_plan_weighs_the_banner_against_what_is_coming(at_skirk):
    c = at_skirk
    _link(c)
    c.post(
        f"/api/accounts/{UID}/wishlist",
        json={
            "name": "Futura",
            "future": True,
            "target_label": "My date",
            "target_date": "2027-01-10T18:00:00",
        },
    )
    start = {"pity": 10, "guaranteed": False, "radiance": 0}
    r = c.post(
        f"/api/accounts/{UID}/pull-plan",
        json={"character_start": start, "budget": {"primogems": 16000}},
    )
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["rated"]

    now = {row["name"]: row for row in plan["now"]}
    skirk = now["Skirk"]
    assert skirk["rarity"] == 5 and skirk["banner"] == "Void Star's Advent"
    assert skirk["delta"] is not None and skirk["pulls_by_end"] == 100
    assert skirk["chance"] == pytest.approx(character_curve(1, CharacterStart(10)).within(100))
    assert now["Mika"]["rarity"] == 4 and now["Mika"]["delta"] is not None

    coming = {row["name"]: row for row in plan["coming"]}
    assert "Skirk" not in coming  # released: it's in the game data
    testa = coming["Testa"]
    assert testa["source"] == "revealed" and testa["expected"] and testa["url"].endswith("/3")
    # Pulls count until the end of the expected phase (phase 1 unless the player picks 2).
    assert [ph["label"][-7:] for ph in testa["phases"]] == ["phase 1", "phase 2"]
    assert testa["deadline"] == testa["phases"][0]["end"]
    assert testa["if_you_pull"][0]["name"] == "Skirk"
    assert testa["if_you_pull"][0]["later"] <= testa["if_you_save"]
    assert coming["Futura"]["source"] == "wishlist"

    verdict = plan["verdict"]
    assert verdict["kind"] in ("pull", "maybe", "save", "choose") and verdict["about"] == "Skirk"
    assert any("Testa" in line for line in verdict["lines"])


def test_a_costly_pull_becomes_the_players_choice():
    x = {"name": "Skirk", "delta": 8, "owned": False, "chance": 0.7}
    x["after"] = {"label": "Melt", "score": 90}

    def coming(save, later):
        pull = [{"name": "Skirk", "later": later, "both": later}]
        return [{"name": "Testa", "when": "Expected in 9.9 · ~x", "if_you_save": save,
                 "if_you_pull": pull}]  # fmt: skip

    teams = {"teams": [{"score": 82}]}
    cheap = pulls._verdict([x], coming(0.9, 0.8), teams, 82)
    assert cheap["kind"] == "pull" and cheap["title"] == "Pull for Skirk"
    costly = pulls._verdict([x], coming(0.64, 0.13), teams, 82)
    assert costly["kind"] == "choose" and costly["title"] == "Skirk now, or save for Testa"
    assert "64% if you save, 13% if you pull for Skirk first" in costly["lines"][-1]


def test_pull_plan_without_characters_gives_odds_only(at_skirk):
    c = at_skirk
    _link(c, sync=False)
    plan = c.post(f"/api/accounts/{UID}/pull-plan", json={}).json()
    assert not plan["rated"] and plan["verdict"]["kind"] == "unknown"
    assert plan["now"][0]["name"] == "Skirk" and plan["now"][0]["delta"] is None


def test_can_i_get_all_of_these(at_skirk):
    c = at_skirk
    _link(c, sync=False)
    goals = [
        {"name": "Testa", "kind": "weapon", "deadline": "2026-12-08 17:59:00"},
        {"name": "Skirk", "kind": "character", "deadline": "2026-11-03 14:59:00"},
        {"name": "Testa", "kind": "character", "deadline": "2026-12-08 17:59:00"},
    ]
    body = {
        "character_start": {"pity": 56},
        "weapon_start": {"pity": 21},
        "budget": {"primogems": 16000, "daily_primogems": 160},
        "goals": goals,
    }
    r = c.post(f"/api/accounts/{UID}/pull-plan/goals", json=body)
    assert r.status_code == 200, r.text
    plan = r.json()
    # In deadline order, a character before their weapon on the same date.
    assert [(g["name"], g["kind"]) for g in plan["goals"]] == [
        ("Skirk", "character"),
        ("Testa", "character"),
        ("Testa", "weapon"),
    ]
    assert plan["goals"][0]["pulls_by_then"] == 100 + 14  # 14 days of 160 a day
    ladder = [g["all_so_far"] for g in plan["goals"]]
    assert ladder == sorted(ladder, reverse=True) and plan["all"] == ladder[-1]
    first = character_curve(1, CharacterStart(pity=56)).within(114)
    assert ladder[0] == pytest.approx(first)
    skip = {(s["name"], s["kind"]): s["rest"] for s in plan["skip"]}
    assert skip[("Skirk", "character")] >= plan["all"]  # skipping one never hurts the rest
    assert (
        plan["expected_pulls"] > 100
        and plan["pulls_available"] == plan["goals"][-1]["pulls_by_then"]
    )

    too_many = {**body, "goals": goals * 4}
    assert c.post(f"/api/accounts/{UID}/pull-plan/goals", json=too_many).status_code == 422
