"""Team 2 for Spiral Abyss: saved beside Team 1 and never sharing a character with it."""

from fake_hoyo import UID
from sqlmodel import Session
from test_linking import linked_client  # noqa: F401  (fixture)
from test_played import _link

from app.sources import hoyolab
from app.storage import repository as repo
from app.storage.db import get_engine

PEOPLE = [
    ("10000089", "Furina", "Hydro"),
    ("10000032", "Bennett", "Pyro"),
    ("10000023", "Xiangling", "Pyro"),
    ("10000047", "Kaedehara Kazuha", "Anemo"),
    ("10000025", "Xingqiu", "Hydro"),
    ("10000031", "Fischl", "Electro"),
    ("10000043", "Sucrose", "Anemo"),
    ("10000052", "Raiden Shogun", "Electro"),
    ("10000073", "Nahida", "Dendro"),
]
FIRST = ["Bennett", "Xiangling", "Kaedehara Kazuha", "Furina"]
SECOND = ["Xingqiu", "Fischl", "Sucrose", "Raiden Shogun"]


def _roster(monkeypatch, people=PEOPLE):
    from test_linking import ROSTER

    roster = [{**ROSTER[0], "id": i, "name": n, "element": e} for i, n, e in people]

    async def fetch(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", fetch)


def test_team_two_never_shares_a_character_with_team_one(linked_client, monkeypatch):  # noqa: F811
    _roster(monkeypatch)
    c = linked_client
    _link(c)
    url = f"/api/accounts/{UID}/teams/second"
    current = f"/api/accounts/{UID}/teams/current"

    got = c.get(url).json()
    assert got["names"] is None and got["first"] is None and got["options"] == []
    assert got["built"] == 9

    assert c.put(current, json={"names": FIRST}).status_code == 200
    got = c.get(url).json()
    assert got["first"] == FIRST and got["options"]
    for o in got["options"]:
        assert not {x["name"] for x in o["team"]["members"]} & set(FIRST)

    r = c.put(url, json={"names": SECOND[:3] + ["Bennett"]})
    assert r.status_code == 400 and "Bennett is already in Team 1" in r.text
    r = c.put(url, json={"names": SECOND})
    assert r.status_code == 200, r.text
    assert r.json()["names"] == SECOND and r.json()["team"]["grade"] in "SABCD"
    assert not {s["in"] for s in r.json()["swaps"]} & set(FIRST)

    r = c.put(current, json={"names": FIRST[:3] + ["Fischl"]})
    assert r.status_code == 400 and "Fischl is already in Team 2" in r.text
    got = c.get(current).json()
    assert got["names"] == FIRST and got["second"] == SECOND
    assert not {s["in"] for s in got["swaps"]} & set(SECOND)

    assert c.delete(url).status_code == 204
    assert c.get(url).json()["names"] is None
    assert c.get(current).json()["second"] is None


def test_a_team_two_with_a_character_no_longer_known_still_loads(linked_client, monkeypatch):  # noqa: F811
    _roster(monkeypatch)
    c = linked_client
    _link(c)
    assert c.put(f"/api/accounts/{UID}/teams/current", json={"names": FIRST}).status_code == 200
    with Session(get_engine()) as s:
        account = repo.get_account(s, "local", UID)
        repo.save_second_team(s, account.id, ["Xingqiu", "Fischl", "Sucrose", "Nobody Known"])
    got = c.get(f"/api/accounts/{UID}/teams/second").json()
    assert got["names"] == ["Xingqiu", "Fischl", "Sucrose", "Nobody Known"]
    assert "team" not in got and got["first"] == FIRST
