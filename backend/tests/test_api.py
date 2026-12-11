import json
from datetime import datetime

from fake_hoyo import UID, make_records, page_url


def _import(client) -> dict:
    r = client.post("/api/imports", json={"url": page_url()})
    assert r.status_code == 202
    status = client.get(f"/api/imports/{r.json()['id']}").json()
    assert status["status"] == "done", status
    return status


def test_meta(client):
    meta = client.get("/api/meta").json()
    assert meta["mode"] == "local"
    major, minor = meta["game_version"].split(".")  # whichever the repo's data is for
    assert (int(major), int(minor)) >= (7, 2)
    assert meta["items"] > 300


def test_import_overview_and_wishes(client):
    status = _import(client)
    assert status["added"] == 80 and status["uid"] == UID

    accounts = client.get("/api/accounts").json()
    assert accounts[0]["uid"] == UID and accounts[0]["wish_count"] == 80
    assert accounts[0]["region"] == "os_asia"

    overview = client.get(f"/api/accounts/{UID}/overview").json()
    char = next(t for t in overview["tracks"] if t["track"] == "character")
    assert char["pity5"] == 15 and char["pity5_exact"]
    assert char["guarantee"] == "yes"  # Diluc: a lost 50/50
    assert char["five_stars"][0]["outcome"] == "lost"
    weapon = next(t for t in overview["tracks"] if t["track"] == "weapon")
    assert weapon["pity5"] == 5 and weapon["guarantee"] == "no"

    wishes = client.get(f"/api/accounts/{UID}/wishes", params={"min_rank": 4}).json()
    assert wishes["total"] == 3
    assert all(isinstance(w["id"], str) and len(w["id"]) == 19 for w in wishes["items"])

    # Importing again adds nothing.
    assert _import(client)["added"] == 0


def test_dashboard_follows_new_wishes_settings_and_game_data(client, fake):
    _import(client)
    url = f"/api/accounts/{UID}/overview"
    char = lambda o: next(t for t in o["tracks"] if t["track"] == "character")  # noqa: E731
    before = client.get(url).json()
    assert char(before)["pity5"] == 15
    assert client.get(url).json()["tracks"] == before["tracks"]

    # Three newer pulls arrive: the next look must count them (the state isn't served stale).
    newest = max(int(r["id"]) for r in fake.by_type["301"])
    later = datetime(2026, 9, 2)
    fake.by_type["301"] += make_records("301", 3, newest, later, {})
    assert _import(client)["added"] == 3
    assert char(client.get(url).json())["pity5"] == 18
    assert client.get(f"/api/accounts/{UID}/wishes").json()["total"] == 83

    # A setting changes the answer too.
    r = client.put(f"/api/accounts/{UID}/tracks/character", json={"guarantee": "no"})
    assert char(r.json())["override"]["guarantee"] == "no"

    # A game-data update starts from scratch (the kept states live on the old catalog).
    from app.services.gamedata import reload_catalog

    old = client.app.state.catalog
    assert old._memo["engine_states"]
    reload_catalog(client.app, client.app.state.settings)
    assert client.app.state.catalog is not old
    assert client.get(url).json()["tracks"] == client.get(url).json()["tracks"]


def test_weapon_target_and_fate_points(client):
    _import(client)
    r = client.put(
        f"/api/accounts/{UID}/targets",
        json={"banner_id": "7.0-1-302", "target": "Crimson Moon's Semblance"},
    )
    assert r.status_code == 200, r.text
    weapon = next(t for t in r.json()["tracks"] if t["track"] == "weapon")
    assert weapon["five_stars"][0]["outcome"] == "off_target"
    bad = client.put(
        f"/api/accounts/{UID}/targets", json={"banner_id": "7.0-1-302", "target": "Dull Blade"}
    )
    assert bad.status_code == 400


def test_uigf_round_trip(client):
    _import(client)
    exported = client.get(f"/api/accounts/{UID}/export").json()
    assert exported["info"]["version"] == "v4.2"
    records = exported["hk4e"][0]["list"]
    assert len(records) == 80
    assert all(r["item_id"] for r in records)
    assert {r["uigf_gacha_type"] for r in records} == {"301", "302"}
    before = client.get(f"/api/accounts/{UID}/overview").json()

    assert client.delete(f"/api/accounts/{UID}").status_code == 204
    assert client.get("/api/accounts").json() == []

    files = {"file": ("uigf.json", json.dumps(exported), "application/json")}
    result = client.post("/api/imports/uigf", files=files).json()
    assert result["accounts"][0] == {"uid": UID, "records": 80, "added": 80, "skipped": 0}
    after = client.get(f"/api/accounts/{UID}/overview").json()
    assert after["tracks"] == before["tracks"]


def test_bad_url_and_expired_key(client, fake):
    r = client.post("/api/imports", json={"url": "https://example.com/nothing-here"})
    assert r.status_code == 400 and r.json()["code"] == "bad_url"

    fake.fail_with = [-101]
    r = client.post("/api/imports", json={"url": page_url()})
    status = client.get(f"/api/imports/{r.json()['id']}").json()
    assert status["status"] == "error"
    assert status["error"]["code"] == "authkey_expired"


def test_planner(client):
    body = {
        "goal": "character_then_weapon",
        "copies": 1,
        "weapon_copies": 1,
        "character_start": {"pity": 70, "guaranteed": True},
        "budget": {"primogems": 16000, "fates": 20},
    }
    plan = client.post("/api/planner", json=body).json()
    assert plan["available_pulls"] == 120
    assert 0 < plan["probability"] < 1
    assert plan["pulls_for"]["50"] <= plan["pulls_for"]["90"]
    assert plan["curve"][0] == {"pulls": 0, "p": 0.0}
    # Guaranteed at pity 70: the character is certain within 20 pulls; the weapon then takes at
    # most two 5★ at the weapon banner's effective hard pity of 77.
    assert plan["worst_case_pulls"] == 20 + 2 * 77


def test_planner_worst_case_accounts_for_starting_pity(client):
    body = {"goal": "character", "character_start": {"pity": 16}}
    plan = client.post("/api/planner", json=body).json()
    assert plan["worst_case_pulls"] == 180 - 16
