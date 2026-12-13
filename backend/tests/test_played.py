"""Teams the player used (Battle Chronicle), rated; the best-swap search; "rate any team"."""

import asyncio

import genshin
from fake_hoyo import UID
from test_linking import linked_client  # noqa: F401  (fixture)

from app.recommend.teams import Member, _score, best_swaps, score_team
from app.sources import hoyolab

ABYSS = {
    "start_time": "1790000000",
    "end_time": "1792000000",
    "max_floor": "12-3",
    "total_star": 34,
    "floors": [
        {
            "index": 12,
            "levels": [
                {
                    "index": 3,
                    "star": 2,
                    "battles": [
                        {
                            "index": 1,
                            "avatars": [
                                {"id": i} for i in (10000032, 10000023, 10000047, 10000089)
                            ],
                        },
                        {
                            "index": 2,
                            "avatars": [
                                {"id": i} for i in (10000150, 10000143, 10000109, 10000140)
                            ],
                        },
                    ],
                },
                {
                    "index": 2,
                    "star": 3,
                    "battles": [
                        {
                            "index": 1,
                            "avatars": [
                                {"id": i} for i in (10000032, 10000023, 10000047, 10000089)
                            ],
                        }
                    ],
                },
            ],
        }
    ],
}
THEATER = {
    "data": [
        {
            "has_data": True,
            "has_detail_data": True,
            "schedule": {"start_time": "1790000000", "end_time": "1792000000"},
            "stat": {"difficulty_id": 4, "max_round_id": 8, "medal_num": 6},
            "detail": {
                "rounds_data": [
                    {
                        "round_id": 1,
                        "is_get_medal": True,
                        "avatars": [
                            {"avatar_id": 10000089, "name": "Furina", "avatar_type": 1},
                            {"avatar_id": 10000025, "name": "Xingqiu", "avatar_type": 2},
                            {"avatar_id": 10000032, "name": "Bennett", "avatar_type": 3},
                            {"avatar_id": 10000023, "name": "Xiangling", "avatar_type": 1},
                        ],
                    }
                ]
            },
        },
        {"has_data": False, "has_detail_data": False, "schedule": {"start_time": "1"}},
    ]
}
ONSLAUGHT = {
    "data": [
        {
            "schedule": {"name": "Season 3", "start_time": "1790000000", "end_time": "1792000000"},
            "single": {
                "has_data": True,
                "best": {"difficulty": 5, "second": 61},
                "challenge": [
                    {
                        "name": "Boss",
                        "second": 61,
                        "monster": {"name": "Lord of the Hidden Depths"},
                        "teams": [
                            {"avatar_id": 10000052, "name": "Raiden Shogun"},
                            {"avatar_id": 10000089, "name": "Furina"},
                            {"avatar_id": 10000032, "name": "Bennett"},
                            {"avatar_id": 10000047, "name": "Kaedehara Kazuha"},
                        ],
                    }
                ],
            },
        }
    ]
}


def test_readers_keep_every_team():
    abyss = hoyolab.abyss_teams(ABYSS)
    assert abyss["max_floor"] == "12-3" and len(abyss["teams"]) == 3
    first = abyss["teams"][0]
    assert (first["floor"], first["chamber"], first["half"], first["stars"]) == (12, 3, 1, 2)
    assert [m["id"] for m in first["members"]] == ["10000032", "10000023", "10000047", "10000089"]
    assert hoyolab.abyss_teams({"floors": []}) is None

    theater = hoyolab.theater_teams(THEATER)
    assert theater["difficulty"] == 4 and theater["best_act"] == 8
    kinds = [m["kind"] for m in theater["acts"][0]["members"]]
    assert kinds == ["own", "trial", "support", "own"]

    onslaught = hoyolab.onslaught_teams(ONSLAUGHT)
    assert onslaught["name"] == "Season 3" and onslaught["fights"][0]["seconds"] == 61
    assert onslaught["fights"][0]["boss"] == "Lord of the Hidden Depths"


def test_fetch_reads_the_last_abyss_when_this_one_is_empty_and_never_touches_privacy(monkeypatch):
    calls = []

    class FakeClient:
        async def _request_genshin_record(self, endpoint, uid, **kwargs):
            calls.append((endpoint, kwargs.get("payload")))
            if endpoint == "spiralAbyss":
                return {"floors": []} if kwargs["payload"]["schedule_type"] == 1 else ABYSS
            if endpoint == "role_combat":
                raise genshin.errors.DataNotPublic({"retcode": 10102})
            return ONSLAUGHT

        async def update_settings(self, *a, **k):  # pragma: no cover
            raise AssertionError("privacy settings must never change")

    monkeypatch.setattr(hoyolab, "make_client", lambda *a, **k: FakeClient())
    out = asyncio.run(hoyolab.fetch_played_teams({"ltoken_v2": "x", "ltuid_v2": "1"}, UID))
    assert [c[0] for c in calls] == ["spiralAbyss", "spiralAbyss", "role_combat", "hard_challenge"]
    assert out["abyss"]["max_floor"] == "12-3"
    assert out["theater"] is None and "Battle Chronicle" in out["theater_error"]
    assert out["onslaught"]["fights"]


def _m(name, element, power, role="sub_dps", **kw):
    return Member(name=name, element=element, role=role, power=power, **kw)


def test_best_swaps_match_trying_everything():
    pool = [
        _m("A", "Pyro", 0.9, "dps"),
        _m("B", "Hydro", 0.8),
        _m("C", "Anemo", 0.7),
        _m("D", "Geo", 0.3, shields=True),
        _m("E", "Cryo", 0.85),
        _m("F", "Hydro", 0.75, heals=True),
        _m("G", "Electro", 0.0),  # unbuilt: never suggested
    ]
    team = tuple(pool[:4])
    swaps = best_swaps(team, pool, {}, k=4)
    base = score_team(team, {}).score
    # Brute force: the best score reachable by changing exactly one member.
    brute = max(
        _score_names(team, i, m) for i in range(4) for m in pool if m not in team and m.power > 0
    )
    assert swaps and swaps[0]["delta"] == brute - base
    assert all(s["in"] != "G" for s in swaps)
    assert len({s["out"] for s in swaps}) == len(swaps)  # one suggestion per slot
    # Excluded characters (the other Abyss half) are never suggested.
    assert all(
        s["in"] != swaps[0]["in"] for s in best_swaps(team, pool, {}, exclude={swaps[0]["in"]})
    )


def _score_names(team, i, m):
    from app.recommend.teams import _facts

    return _score(tuple(_facts((*team[:i], m, *team[i + 1 :]))))


def test_no_swap_when_nothing_helps():
    pool = [_m(n, e, 0.9) for n, e in zip("ABCD", ("Pyro", "Hydro", "Anemo", "Geo"), strict=True)]
    weak = [_m(n, "Geo", 0.05) for n in "WXYZ"]
    assert best_swaps(tuple(pool), pool + weak, {}) == []


def _link(c):
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")


def test_played_teams_are_rated_with_swaps(linked_client, monkeypatch):  # noqa: F811
    async def played(cookies, uid):
        return {
            "fetched_at": "2026-10-12T00:00:00Z",
            "abyss": hoyolab.abyss_teams(ABYSS),
            "theater": hoyolab.theater_teams(THEATER),
            "onslaught": hoyolab.onslaught_teams(ONSLAUGHT),
        }

    monkeypatch.setattr(hoyolab, "fetch_played_teams", played)
    c = linked_client
    _link(c)
    r = c.get(f"/api/accounts/{UID}/teams/played")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["available"] and body["linked"]

    abyss = body["abyss"]
    assert abyss["max_floor"] == "12-3" and len(abyss["teams"]) == 2  # one team used twice
    first = abyss["teams"][0]
    assert [m["name"] for m in first["team"]["members"]] == [
        "Bennett",
        "Xiangling",
        "Kaedehara Kazuha",
        "Furina",
    ]
    assert first["where"] == "Floor 12 · Chambers 2–3 · 1st half"
    assert first["team"]["grade"] in "SABCD" and 0 <= first["team"]["score"] <= 100
    # The deepest chamber's two halves are compared with the best pair you can make.
    pair = abyss["pair"]
    assert (pair["floor"], pair["chamber"]) == (12, 3) and len(pair["yours"]) == 2

    theater = body["theater"]["teams"][0]
    trial = {m["name"]: m["trial"] for m in theater["team"]["members"]}
    assert trial["Xingqiu"] and trial["Bennett"] and not trial["Furina"]
    assert "swap" not in theater  # Theater limits who may enter: no roster-wide swaps

    fight = body["onslaught"]["teams"][0]
    assert fight["where"] == "Lord of the Hidden Depths · 61s"


def test_rate_any_team(linked_client):  # noqa: F811
    c = linked_client
    _link(c)
    names = ["Furina", "Bennett", "Xiangling", "Kaedehara Kazuha"]
    r = c.get(f"/api/accounts/{UID}/teams/rate", params=[("names", n) for n in names])
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["name"] for m in body["team"]["members"]] == names
    assert body["team"]["grade"] in "SABCD" and isinstance(body["swaps"], list)
    bad = c.get(f"/api/accounts/{UID}/teams/rate", params=[("names", "Furina")] * 4)
    assert bad.status_code == 400
    unknown = names[:3] + ["Nobody At All"]
    assert (
        c.get(f"/api/accounts/{UID}/teams/rate", params=[("names", n) for n in unknown]).status_code
        == 404
    )


def test_unlinked_or_unsynced_accounts_say_so(client):
    from sqlmodel import Session

    from app.storage import repository as repo
    from app.storage.db import get_engine

    with Session(get_engine()) as s:
        repo.ensure_local_profile(s)
        repo.get_or_create_account(s, "local", UID, None)
    body = client.get(f"/api/accounts/{UID}/teams/played").json()
    assert body == {"linked": False, "available": False}


def test_the_team_you_play_now(linked_client, monkeypatch):  # noqa: F811
    from test_linking import ROSTER

    people = [("10000089", "Furina", "Hydro"), ("10000032", "Bennett", "Pyro")]
    people += [("10000023", "Xiangling", "Pyro"), ("10000047", "Kaedehara Kazuha", "Anemo")]
    roster = [{**ROSTER[0], "id": i, "name": n, "element": e} for i, n, e in people]

    async def fetch(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", fetch)
    c = linked_client
    _link(c)
    url = f"/api/accounts/{UID}/teams/current"
    assert c.get(url).json() == {"names": None, "second": None}
    names = ["Bennett", "Xiangling", "Kaedehara Kazuha", "Furina"]
    r = c.put(url, json={"names": names})
    assert r.status_code == 200, r.text
    assert r.json()["names"] == names and r.json()["team"]["grade"] in "SABCD"
    got = c.get(url).json()
    assert got["names"] == names and [m["name"] for m in got["team"]["members"]] == names
    # Only characters you own, four different ones.
    assert c.put(url, json={"names": names[:3] + ["Xingqiu"]}).status_code == 400
    assert c.put(url, json={"names": names[:3] + ["Bennett"]}).status_code == 400
    assert c.put(url, json={"names": names[:3]}).status_code == 422
    assert c.delete(url).status_code == 204
    assert c.get(url).json() == {"names": None, "second": None}


def test_best_teams_with_one_character(linked_client, monkeypatch):  # noqa: F811
    from test_linking import ROSTER

    people = [("10000089", "Furina", "Hydro"), ("10000032", "Bennett", "Pyro")]
    people += [("10000023", "Xiangling", "Pyro"), ("10000047", "Kaedehara Kazuha", "Anemo")]
    people += [("10000025", "Xingqiu", "Hydro")]
    roster = [{**ROSTER[0], "id": i, "name": n, "element": e} for i, n, e in people]

    async def fetch(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", fetch)
    c = linked_client
    _link(c)
    r = c.get(f"/api/accounts/{UID}/teams/with/Xiangling")
    assert r.status_code == 200, r.text
    teams = r.json()["teams"]
    assert teams and all("Xiangling" in [m["name"] for m in t["members"]] for t in teams)
    assert all(
        t["grade"] in "SABCD" and t["carry"] in [m["name"] for m in t["members"]] for t in teams
    )
    assert all(t["role_here"] for t in teams)
    assert c.get(f"/api/accounts/{UID}/teams/with/Nobody").status_code == 404


def test_stellar_section_and_role_needs(linked_client, monkeypatch):  # noqa: F811
    from test_linking import ROSTER

    people = [("10000089", "Furina", "Hydro"), ("10000032", "Bennett", "Pyro")]
    people += [("10000023", "Xiangling", "Pyro"), ("10000047", "Kaedehara Kazuha", "Anemo")]
    people += [("10000025", "Xingqiu", "Hydro")]
    roster = [{**ROSTER[0], "id": i, "name": n, "element": e} for i, n, e in people]

    async def fetch(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", fetch)
    c = linked_client
    _link(c)
    for key, shown in (("Stellar-Swirl", "Stellar Swirl"), ("Melt", "Melt")):
        r = c.get(f"/api/accounts/{UID}/teams/focus", params={"reaction": key}).json()
        assert r["shown"] == shown and r["needs"]
        assert r["upgrades"] == [] or all(u["delta"] > 0 for u in r["upgrades"])
    swirl = c.get(f"/api/accounts/{UID}/teams/focus", params={"reaction": "Stellar-Swirl"}).json()
    assert "Traveler" in swirl["converters"] and swirl["teams"] == []  # no converter owned
    melt = c.get(f"/api/accounts/{UID}/teams/focus", params={"reaction": "Melt"}).json()
    assert any("main damage dealer" in n for n in melt["needs"])
    bad = c.get(f"/api/accounts/{UID}/teams/focus", params={"reaction": "Swirl"})
    assert bad.status_code == 400
    names = [p[1] for p in people]
    params = [("names", n) for n in names] + [("needs", "healer")]
    r = c.get(f"/api/accounts/{UID}/teams/custom", params=params)
    assert r.status_code == 200, r.text
    bad = c.get(
        f"/api/accounts/{UID}/teams/custom",
        params=[("names", n) for n in names] + [("needs", "dancer")],
    )
    assert bad.status_code == 400
