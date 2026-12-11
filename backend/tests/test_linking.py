"""Account linking: login steps, cookie parsing, sync and roster (HoYoverse mocked)."""

import asyncio
import json
import logging
from dataclasses import replace

import genshin
import pytest
from fake_hoyo import SENTINEL_AUTHKEY, UID, page_url  # noqa: F401  (fixtures below)
from genshin.models import ActionTicket, AppLoginResult, SessionMMT, SessionMMTv4

from app.api.linking import crit_value
from app.sources import hoyolab
from app.sources.common import SourceError

PASSWORD = "Hunter2-SeNtInEl-Password"
LOGIN_COOKIES = {
    "stoken": "v2_STOKEN_SeNtInEl",
    "ltuid_v2": "123456789",
    "ltmid_v2": "mid_abc",
    "account_id_v2": "123456789",
    "account_mid_v2": "mid_abc",
}
FRESH = {"ltoken_v2": "v2_LTOKEN_SeNtInEl", "cookie_token_v2": "v2_CT_SeNtInEl"}


class FakeAuthClient:
    """Scripted stand-in for genshin.Client's app-login internals."""

    def __init__(self, script: list):
        self.script = script
        self.calls: list[tuple] = []

    async def _app_login(self, account, password, *, device_id, mmt_result=None, ticket=None):
        self.calls.append(("login", device_id, mmt_result, ticket))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    async def _send_verification_email(self, ticket, *, mmt_result=None):
        self.calls.append(("send_email", mmt_result))
        return None

    async def _verify_email(self, code, ticket):
        self.calls.append(("verify_email", code))


@pytest.fixture
def fake_auth(monkeypatch):
    holder = {}

    def install(script):
        client = FakeAuthClient(script)
        holder["client"] = client
        monkeypatch.setattr(hoyolab, "make_client", lambda *a, **k: client)

        async def scripted_login(client, account, password, **kwargs):
            return await client._app_login(account, password, **kwargs)

        monkeypatch.setattr(hoyolab, "app_login", scripted_login)
        return client

    async def fake_fetch(cookies, *, token_types):
        assert cookies["stoken"] == LOGIN_COOKIES["stoken"]
        return dict(FRESH)

    monkeypatch.setattr(genshin, "fetch_cookie_with_stoken_v2", fake_fetch)
    return install


def run(coro):
    return asyncio.run(coro)


def test_straight_login_returns_full_cookie_set(fake_auth):
    fake_auth([AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    step = run(hoyolab.login_step(flows, "me@example.com", PASSWORD))
    assert step.status == "linked"
    assert step.cookies == {**LOGIN_COOKIES, **FRESH}
    assert flows._flows == {}


def test_captcha_v4_then_login(fake_auth):
    mmt = SessionMMTv4(gt="cid", risk_type="slide", session_id="sess-1", new_captcha=1, success=1)
    client = fake_auth([mmt, AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    step = run(hoyolab.login_step(flows, "me@example.com", PASSWORD))
    assert step.status == "captcha"
    assert step.captcha["version"] == 4 and step.captcha["session_id"] == "sess-1"
    assert step.captcha["for_new_os_app"] is True

    answer = {
        "captcha_id": "cid",
        "lot_number": "lot",
        "pass_token": "pt",
        "gen_time": "123",
        "captcha_output": "out",
    }
    step = run(
        hoyolab.login_step(flows, "me@example.com", PASSWORD, flow_id=step.flow_id, captcha=answer)
    )
    assert step.status == "linked"
    # The same device id must be used across the whole flow.
    assert client.calls[0][1] == client.calls[1][1]
    assert client.calls[1][2].session_id == "sess-1"


def test_email_verification_flow(fake_auth):
    ticket = ActionTicket(
        risk_ticket="rt", verify_str=json.dumps({"ticket": "tk", "verify_type": "email"})
    )
    client = fake_auth([ticket, AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    step = run(hoyolab.login_step(flows, "me@example.com", PASSWORD))
    assert step.status == "email_code"
    with pytest.raises(SourceError) as err:
        run(hoyolab.login_step(flows, "me@example.com", PASSWORD, flow_id=step.flow_id))
    assert err.value.code == "code_required"
    step = run(
        hoyolab.login_step(
            flows, "me@example.com", PASSWORD, flow_id=step.flow_id, email_code="123456"
        )
    )
    assert step.status == "linked"
    assert ("verify_email", "123456") in client.calls


def test_captcha_v3_view(fake_auth):
    mmt = SessionMMT(gt="g", challenge="c", new_captcha=1, success=1, session_id="s3")
    fake_auth([mmt])
    step = run(hoyolab.login_step(hoyolab.LoginFlows(), "me@example.com", PASSWORD))
    assert step.captcha == {
        "version": 3,
        "gt": "g",
        "challenge": "c",
        "new_captcha": 1,
        "session_id": "s3",
        "api_server": "api-na.geetest.com",
    }


def test_wrong_password_is_friendly_and_password_is_never_kept(fake_auth, caplog):
    fake_auth([genshin.errors.AccountLoginFail({"retcode": -3208, "message": "bad"})])
    flows = hoyolab.LoginFlows()
    with caplog.at_level(logging.DEBUG), pytest.raises(SourceError) as err:
        run(hoyolab.login_step(flows, "me@example.com", PASSWORD))
    assert err.value.code == "wrong_password"
    assert PASSWORD not in repr(flows._flows) and PASSWORD not in caplog.text


def test_parse_cookie_text_formats():
    text = (
        "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m; _ga=x"
    )
    parsed = hoyolab.parse_cookie_text(text)
    assert set(parsed) == {
        "ltoken_v2",
        "ltuid_v2",
        "cookie_token_v2",
        "account_id_v2",
        "account_mid_v2",
    }
    assert hoyolab.can_fetch_wishes(parsed) and hoyolab.can_fetch_roster(parsed)
    lines = "ltoken_v2\tv2_A\nltuid_v2\t1"
    assert hoyolab.parse_cookie_text(lines) == {"ltoken_v2": "v2_A", "ltuid_v2": "1"}
    assert not hoyolab.can_fetch_wishes(hoyolab.parse_cookie_text(lines))
    with pytest.raises(SourceError):
        hoyolab.check_cookie_set({"_ga": "x"})


def test_crit_value():
    artifact = {
        "sub_stats": [
            {"name": "CRIT Rate", "value": "3.9%", "rolls": 1},
            {"name": "CRIT DMG", "value": "14.0%", "rolls": 2},
            {"name": "ATK", "value": "19", "rolls": 1},
        ]
    }
    assert crit_value(artifact) == 21.8


# --- End to end through the API ------------------------------------------------------------

ROSTER = [
    {
        "id": "10000089",
        "name": "Furina",
        "element": "Hydro",
        "rarity": 5,
        "level": 90,
        "constellation": 1,
        "friendship": 10,
        "weapon": {
            "name": "Splendor of Tranquil Waters",
            "rarity": 5,
            "level": 90,
            "refinement": 1,
            "main_stat": {"name": "Base ATK", "value": "542"},
            "sub_stat": {"name": "CRIT DMG", "value": "88.2%"},
        },
        "talents": [{"name": "Normal Attack", "level": 1}],
        "artifacts": [
            {
                "slot": 1,
                "slot_name": "Flower of Life",
                "name": "x",
                "set": "Golden Troupe",
                "rarity": 5,
                "level": 20,
                "main_stat": {"name": "HP", "value": "4780"},
                "sub_stats": [{"name": "CRIT Rate", "value": "10.5%", "rolls": 3}],
            }
        ],
        "stats": {"Max HP": "40000"},
    }
]


PROGRESS = {
    "fetched_at": "2026-09-30T00:00:00Z",
    "stats": {"anemoculus_number": 66, "common_chest_number": 900, "precious_chest_number": 40},
    "regions": [
        {
            "id": 1,
            "parent": 0,
            "name": "Mondstadt",
            "explored": 100.0,
            "areas": [{"name": "Starfell Valley", "explored": 100.0}],
        }
    ],
}


@pytest.fixture
def linked_client(client, monkeypatch):
    async def accounts(cookies):
        return [
            {
                "uid": UID,
                "nickname": "Traveler",
                "level": 58,
                "server": "os_asia",
                "server_name": "Asia",
            }
        ]

    async def authkey(cookies, uid, on_refresh=None):
        return SENTINEL_AUTHKEY, cookies

    async def roster(cookies, uid):
        return ROSTER

    monkeypatch.setattr(hoyolab, "genshin_accounts", accounts)
    monkeypatch.setattr(hoyolab, "wish_authkey", authkey)

    async def status(cookies, uid):
        return {
            "fetched_at": "2026-09-30T00:00:00Z",
            "notes": {"resin": 120, "max_resin": 200, "commissions_done": 4},
            "diary": {"month_primogems": 3200, "last_month_primogems": 9000},
        }

    monkeypatch.setattr(hoyolab, "fetch_roster", roster)

    async def no_log(cookies, uid, kind, known, page_delay=0.3, utc_offset_hours=8):
        return []

    async def progress(cookies, uid):
        return PROGRESS

    monkeypatch.setattr(hoyolab, "fetch_status", status)
    monkeypatch.setattr(hoyolab, "fetch_progress", progress)

    async def played(cookies, uid):
        return {"fetched_at": "2026-09-30T00:00:00Z", "abyss": None, "theater": None}

    monkeypatch.setattr(hoyolab, "fetch_played_teams", played)
    monkeypatch.setattr(hoyolab, "fetch_currency_log", no_log)  # tests never touch the network
    return client


def test_cookie_link_sync_and_characters(linked_client):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    r = c.post("/api/link/cookies", json={"cookies": cookies})
    assert r.status_code == 200, r.text
    link = r.json()["link"]
    assert link["accounts"][0]["uid"] == UID and link["accounts"][0]["nickname"] == "Traveler"
    assert link["can_fetch_wishes"] and link["can_fetch_roster"]
    assert "v2_A" not in r.text  # cookies never come back

    run_id = c.post(f"/api/link/{link['id']}/sync").json()["id"]
    status = c.get(f"/api/imports/{run_id}").json()
    assert status["status"] == "done", status
    assert status["added"] == 80

    chars = c.get(f"/api/accounts/{UID}/characters").json()
    furina = chars["characters"][0]
    assert furina["name"] == "Furina" and furina["icon"] == "UI_AvatarIcon_Furina"
    assert furina["total_crit_value"] == 21.0
    assert furina["active_sets"] == []
    assert furina["role"]["role"] == "support" and furina["role"]["name"] == "Support"
    assert {"key": "healer", "name": "Healer"} in furina["role"]["tags"]
    assert furina["role"]["reasons"]
    assert all(a["key"] in ("dps", "sub_dps") for a in furina["role"]["also"])

    links = c.get("/api/link").json()
    assert links["secure_storage"] and links["links"][0]["last_sync_at"]

    assert c.delete(f"/api/link/{link['id']}").status_code == 204
    assert c.get("/api/link").json()["links"] == []
    # Unlinking keeps the imported wishes.
    assert c.get("/api/accounts").json()[0]["wish_count"] == 80


def test_bad_cookies_are_rejected(linked_client):
    r = linked_client.post("/api/link/cookies", json={"cookies": "_ga=1; foo=bar; baz=qux"})
    assert r.status_code == 400 and r.json()["code"] == "bad_cookies"


def test_sync_stores_live_status_and_endpoint_serves_it(linked_client):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    status = c.get(f"/api/accounts/{UID}/status", params={"refresh": "false"}).json()
    assert status["available"] and status["linked"]
    assert status["notes"]["resin"] == 120
    assert status["diary"]["month_primogems"] == 3200


def test_sync_refreshes_adventure_rank_and_nickname(linked_client, monkeypatch):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    assert c.get("/api/accounts").json()[0]["adventure_rank"] == 58

    async def levelled_up(cookies):
        return [{"uid": UID, "nickname": "Aether", "level": 60, "server": "os_asia"}]

    monkeypatch.setattr(hoyolab, "genshin_accounts", levelled_up)
    run_id = c.post(f"/api/link/{link['id']}/sync").json()["id"]
    assert c.get(f"/api/imports/{run_id}").json()["status"] == "done"
    account = c.get("/api/accounts").json()[0]
    assert account["adventure_rank"] == 60 and account["nickname"] == "Aether"

    async def broken(cookies):
        raise RuntimeError("HoYoLAB is down")

    monkeypatch.setattr(hoyolab, "genshin_accounts", broken)
    run_id = c.post(f"/api/link/{link['id']}/sync").json()["id"]
    assert c.get(f"/api/imports/{run_id}").json()["status"] == "done"  # a bonus, never fatal
    assert c.get("/api/accounts").json()[0]["adventure_rank"] == 60


def test_auto_sync_only_runs_due_links(linked_client):
    from app.services.scheduler import sync_due_links

    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    c.post("/api/link/cookies", json={"cookies": cookies})
    app = c.app
    assert c.portal.call(sync_due_links, app, 6.0) == 1  # never synced → due
    assert c.get("/api/accounts").json()[0]["wish_count"] == 80
    assert c.portal.call(sync_due_links, app, 6.0) == 0  # just synced → not due


def test_status_never_changes_privacy_settings(monkeypatch):
    calls = {}

    class FakeClient:
        async def get_genshin_notes(self, uid, *, autoauth=True):
            calls["autoauth"] = autoauth
            raise genshin.errors.DataNotPublic({"retcode": 10102, "message": "hidden"})

        async def get_genshin_diary(self, uid):
            raise genshin.errors.GenshinException({"retcode": -1, "message": "x"})

    monkeypatch.setattr(hoyolab, "make_client", lambda *a, **k: FakeClient())
    out = run(hoyolab.fetch_status({"ltoken_v2": "x", "ltuid_v2": "1"}, UID))
    assert calls["autoauth"] is False
    assert "Real-Time Notes" in out["notes_error"]
    assert "diary_error" in out and "notes" not in out


def test_teams_endpoints_respond(linked_client):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    teams = c.get(f"/api/accounts/{UID}/teams").json()
    assert teams["teams"] == []  # one character can't make a team
    assert set(teams) >= {"teams", "best_additions", "current_banner", "banner_all"}
    assert teams["potential"]["level_cap"] == 90 and teams["potential"]["teams"] == []
    w = c.get(f"/api/accounts/{UID}/teams/whatif", params={"names": ["Bennett"]}).json()
    assert w["after"] is None
    chars = c.get("/api/catalog/characters").json()
    assert any(ch["name"] == "Furina" for ch in chars)
    assert [r["name"] for r in teams["roster"]] == ["Furina"]
    assert teams["roster"][0]["level"] == 90 and teams["roster"][0]["ready"]
    custom = f"/api/accounts/{UID}/teams/custom"
    r = c.get(custom, params={"names": ["Furina"]})
    assert r.status_code == 400 and "at least 4" in r.json()["detail"]
    r = c.get(custom, params={"names": ["Furina", "Bennett"]})
    assert r.status_code == 400 and "Bennett" in r.json()["detail"]
    farming = c.get(f"/api/accounts/{UID}/farming")
    assert farming.status_code == 200, farming.text
    assert farming.json()["resin"] is not None and len(farming.json()["week"]) == 7
    endgame = c.get(f"/api/accounts/{UID}/endgame")
    assert endgame.status_code == 200, endgame.text
    assert set(endgame.json()) >= {"abyss", "theater", "onslaught", "server_time"}


def _copy_of(name, element, level):
    base = ROSTER[0]
    weapon = {**base["weapon"], "level": level}
    artifacts = base["artifacts"] if level > 20 else []
    return {
        **base,
        "name": name,
        "element": element,
        "level": level,
        "weapon": weapon,
        "artifacts": artifacts,
    }


def test_custom_teams_use_only_the_picked_characters(linked_client, monkeypatch):
    c = linked_client
    roster = [
        ROSTER[0],
        _copy_of("Bennett", "Pyro", 80),
        _copy_of("Xiangling", "Pyro", 80),
        _copy_of("Kaeya", "Cryo", 70),
        _copy_of("Barbara", "Hydro", 1),
        _copy_of("Sucrose", "Anemo", 80),
    ]

    async def big_roster(cookies, uid):
        return roster

    monkeypatch.setattr(hoyolab, "fetch_roster", big_roster)
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")

    teams = c.get(f"/api/accounts/{UID}/teams").json()
    listed = {r["name"]: r for r in teams["roster"]}
    potential = teams["potential"]
    assert potential["teams"] and all(
        m["target_level"] == 90 for m in potential["teams"][0]["members"] if m["name"] == "Barbara"
    )
    assert "Barbara" in {b["name"] for b in potential["build_next"]}
    assert not listed["Barbara"]["ready"] and listed["Bennett"]["ready"]

    picked = ["Furina", "Bennett", "Kaeya", "Barbara"]
    out = c.get(f"/api/accounts/{UID}/teams/custom", params={"names": picked}).json()
    assert len(out["teams"]) == 1  # exactly one team from four picks, even with unbuilt Barbara
    team = out["teams"][0]
    assert {m["name"] for m in team["members"]} == set(picked)
    assert {m["name"]: m["level"] for m in team["members"]}["Barbara"] == 1
    assert "Barbara is only level 1." in team["cons"]

    out = c.get(
        f"/api/accounts/{UID}/teams/custom", params={"names": list(listed), "around": ["Kaeya"]}
    ).json()
    assert out["teams"] and all("Kaeya" in {m["name"] for m in t["members"]} for t in out["teams"])


def data_until(catalog, version):
    """The catalog as it was before `version`, so tests don't change with each game update."""

    def number(v):
        return tuple(int(n) for n in v.split("."))

    banners = [b for b in catalog.banners if number(b.version) < number(version)]
    return replace(catalog, banners=banners, _profile_cache={}, _regions={}, _memo={})


def test_schedule_and_wishlist(linked_client):
    from app.pity.schedule import next_version_name

    assert next_version_name("7.1") == "7.2" and next_version_name("6.8") == "7.0"
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    c.post("/api/link/cookies", json={"cookies": cookies})
    c.app.state.catalog = data_until(c.app.state.catalog, "7.2")
    sched = c.get(f"/api/accounts/{UID}/schedule").json()
    assert sched["projected"][0]["version"] == "7.2"
    assert sched["projected"][0]["phase1_start"].startswith("2026-11-04")
    r = c.post(
        f"/api/accounts/{UID}/wishlist",
        json={
            "name": "Furina",
            "copies": 1,
            "target_label": "7.2 phase 2 (expected)",
            "target_date": "2026-11-25 18:00:00",
        },
    )
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["kind"] == "character" and entry["icon"] == "UI_AvatarIcon_Furina"
    assert entry["released"]
    assert c.post(f"/api/accounts/{UID}/wishlist", json={"name": "Dull Blade"}).status_code == 400
    # Names match whatever the case; someone not in the game yet needs `future`.
    vesna = c.post(f"/api/accounts/{UID}/wishlist", json={"name": "  vesna "}).json()
    assert vesna["name"] == "Vesna" and vesna["released"]
    assert c.post(f"/api/accounts/{UID}/wishlist", json={"name": "Someone New"}).status_code == 400
    soon = c.post(f"/api/accounts/{UID}/wishlist", json={"name": "Someone New", "future": True})
    assert soon.status_code == 201
    assert soon.json()["kind"] == "character" and not soon.json()["released"]
    bad = {"name": "<script>", "future": True}
    assert c.post(f"/api/accounts/{UID}/wishlist", json=bad).status_code == 400
    names = [e["name"] for e in c.get(f"/api/accounts/{UID}/wishlist").json()]
    assert sorted(names) == ["Furina", "Someone New", "Vesna"]
    for e in c.get(f"/api/accounts/{UID}/wishlist").json():
        assert c.delete(f"/api/accounts/{UID}/wishlist/{e['id']}").status_code == 204
    assert c.get(f"/api/accounts/{UID}/wishlist").json() == []
    chars = c.get("/api/catalog/characters").json()
    assert next(x for x in chars if x["name"] == "Vesna")["release"]


def test_balance_endpoint_with_anchor(linked_client, monkeypatch):
    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)

    async def fake_log(cookies, uid, kind, known, page_delay=0.3, utc_offset_hours=8):
        if kind != "primogem":
            return []
        return [
            {"id": "1", "time": now - timedelta(days=2), "amount": 1600, "reason": "Quest"},
            {"id": "2", "time": now + timedelta(seconds=5), "amount": -160, "reason": "Shop"},
        ]

    monkeypatch.setattr(hoyolab, "fetch_currency_log", fake_log)
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    b = c.get(f"/api/accounts/{UID}/balance", params={"refresh": "false"}).json()
    assert b["primogems"]["needs_anchor"] and b["primogems"]["entries"] == 2  # not a new account
    assert c.put(f"/api/accounts/{UID}/balance", json={"primogems": 3000}).status_code == 200
    b = c.get(f"/api/accounts/{UID}/balance", params={"refresh": "false"}).json()
    assert b["primogems"]["value"] == 3000 - 160
    assert b["primogems"]["source"] == "anchor"


def test_artifacts_from_hoyolab_then_a_good_file(linked_client):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")

    view = c.get(f"/api/accounts/{UID}/artifacts").json()
    assert view["source"] == "hoyolab" and view["good"] is None
    furina = view["characters"][0]
    assert furina["name"] == "Furina" and furina["pieces"][0]["set"] == "Golden Troupe"
    assert furina["empty_slots"] == ["Plume", "Sands", "Goblet", "Circlet"]

    good = {
        "format": "GOOD",
        "version": 2,
        "source": "test",
        "characters": [{"key": "Furina", "level": 90, "constellation": 1}],
        "artifacts": [
            {
                "setKey": "GoldenTroupe",
                "slotKey": "sands",
                "level": 20,
                "rarity": 5,
                "mainStatKey": "hp_",
                "location": "",
                "substats": [{"key": "critRate_", "value": 10.5}, {"key": "critDMG_", "value": 21}],
            }
        ],
    }
    bad = c.post(f"/api/accounts/{UID}/good", files={"file": ("x.json", b"{}", "application/json")})
    assert bad.status_code == 400 and bad.json()["code"] == "not_good"
    r = c.post(
        f"/api/accounts/{UID}/good",
        files={"file": ("good.json", json.dumps(good).encode(), "application/json")},
    )
    assert r.status_code == 200 and r.json()["artifacts"] == 1

    view = c.get(f"/api/accounts/{UID}/artifacts").json()
    assert view["source"] == "good" and view["good"]["artifacts"] == 1
    furina = view["characters"][0]
    assert [ch["slot_name"] for ch in furina["changes"]] == ["Sands"]  # the spare HP% sands
    assert furina["changes"][0]["from"] is None
    assert c.delete(f"/api/accounts/{UID}/good").json() == {"ok": True}
    assert c.get(f"/api/accounts/{UID}/artifacts").json()["source"] == "hoyolab"


def test_kept_answers_follow_a_new_sync_and_a_game_data_update(linked_client, monkeypatch):
    c = linked_client
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    link = c.post("/api/link/cookies", json={"cookies": cookies}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    url = f"/api/accounts/{UID}/artifacts"
    first = c.get(url).json()
    assert c.get(url).json() == first
    assert first["characters"][0]["empty_slots"] == ["Plume", "Sands", "Goblet", "Circlet"]

    # Furina now wears sands too: the next sync must show it, not the kept answer.
    sands = {
        **ROSTER[0]["artifacts"][0],
        "slot": 3,
        "slot_name": "Sands of Eon",
        "main_stat": {"name": "HP", "value": "46.6%"},
    }
    synced = [{**ROSTER[0], "artifacts": [*ROSTER[0]["artifacts"], sands]}]

    async def roster(cookies, uid):
        return synced

    monkeypatch.setattr(hoyolab, "fetch_roster", roster)
    c.post(f"/api/link/{link['id']}/sync")
    assert c.get(url).json()["characters"][0]["empty_slots"] == ["Plume", "Goblet", "Circlet"]

    # A game-data update reloads the catalog and drops every kept answer.
    from app.services.gamedata import reload_catalog

    assert c.app.state.artifacts_cache
    reload_catalog(c.app, c.app.state.settings)
    assert not c.app.state.artifacts_cache


def test_browser_helper_links_with_a_one_time_code(linked_client):
    c = linked_client
    code = c.post("/api/link/helper-code").json()["code"]
    assert len(code) == 10
    cookies = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    body = json.dumps({"code": code.lower(), "cookies": cookies})
    # The helper sends text/plain (no CORS preflight) from its own origin.
    r = c.post(
        "/api/link/helper",
        content=body,
        headers={"Content-Type": "text/plain", "Origin": "chrome-extension://abc"},
    )
    assert r.status_code == 200, r.text
    assert r.headers["access-control-allow-origin"] == "*"
    assert r.json()["link"]["method"] == "helper"
    assert [link["method"] for link in c.get("/api/link").json()["links"]] == ["helper"]
    again = c.post("/api/link/helper", content=body, headers={"Content-Type": "text/plain"})
    assert again.status_code == 400 and again.json()["code"] == "bad_code"  # works once
    junk = c.post("/api/link/helper", content=b"not json", headers={"Content-Type": "text/plain"})
    assert junk.status_code == 400 and junk.headers["access-control-allow-origin"] == "*"


def test_helper_codes_expire_and_stay_few():
    from app.services.helper_codes import CODE_TTL, MAX_PER_PROFILE, HelperCodes

    now = [0.0]
    codes = HelperCodes(clock=lambda: now[0])
    first = codes.create("p1")
    for _ in range(MAX_PER_PROFILE):
        codes.create("p1")
    assert codes.redeem(first) is None  # pushed out by newer codes
    fresh = codes.create("p2")
    now[0] = CODE_TTL + 1
    assert codes.redeem(fresh) is None  # expired


def test_helper_code_survives_a_refused_login(linked_client):
    c = linked_client
    code = c.post("/api/link/helper-code").json()["code"]

    def send(cookies):
        body = json.dumps({"code": code, "cookies": cookies})
        return c.post("/api/link/helper", content=body, headers={"Content-Type": "text/plain"})

    refused = send("_ga=1; foo=bar; baz=qux")  # e.g. signed out of HoYoLAB meanwhile
    assert refused.status_code == 400 and refused.json()["code"] == "bad_cookies"
    good = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"
    assert send(good).status_code == 200  # the same code still works after a refusal
    assert send(good).json()["code"] == "bad_code"  # and is spent once it linked


def _helper_zip(client):
    import io
    import zipfile

    r = client.get("/api/helper.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(r.content))


def test_helper_zip_has_the_extension(client):
    z = _helper_zip(client)
    names = z.namelist()
    prefix = "paimons-planner-helper/"
    assert all(n.startswith(prefix) for n in names)  # one folder, for "Load unpacked"
    files = {n.removeprefix(prefix) for n in names}
    assert {"manifest.json", "popup.html", "popup.css", "popup.js", "README.md"} <= files
    assert {f"icons/icon-{px}.png" for px in (16, 32, 48, 128)} <= files
    # Developer and store material stays out of the download.
    assert not [f for f in files if f.startswith(("tools/", "store/"))]

    manifest = json.loads(z.read(prefix + "manifest.json"))
    assert manifest["manifest_version"] == 3
    assert all(part.isdigit() for part in manifest["version"].split("."))
    assert len(manifest["description"]) <= 132  # the Chrome Web Store's limit
    referenced = [
        *manifest["icons"].values(),
        *manifest["action"]["default_icon"].values(),
        manifest["action"]["default_popup"],
    ]
    assert set(referenced) <= files
    assert "<all_urls>" not in manifest.get("host_permissions", [])
    assert z.read(prefix + "icons/icon-128.png").startswith(b"\x89PNG")


def test_helper_zip_matches_the_store_package(client):
    """The friends' download and extension/tools/package.py ship the same files."""
    import importlib.util

    from app.settings import REPO_DIR

    spec = importlib.util.spec_from_file_location(
        "helper_package", REPO_DIR / "extension" / "tools" / "package.py"
    )
    package = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    names = _helper_zip(client).namelist()
    assert sorted(n.removeprefix("paimons-planner-helper/") for n in names) == (
        package.runtime_files()
    )


class _FakeResponse:
    def __init__(self, data, headers=None):
        self.data = data
        self.headers = headers or {}


class _FakeAppClient:
    """Just enough of genshin.Client for hoyolab.app_login."""

    def __init__(self, response):
        self.response = response
        self.cookies = None
        self.cookie_manager = self

    async def _raw_request(self, method, url, json=None, headers=None):
        self.sent_headers = headers
        return self.response

    def set_cookies(self, cookies):
        self.cookies = cookies


def test_app_login_reads_a_normal_reply():
    import asyncio

    reply = _FakeResponse(
        {"retcode": 0, "data": {"token": {"token": "v2_ST"}, "user_info": {"aid": "1", "mid": "m"}}}
    )
    client = _FakeAppClient(reply)
    result = asyncio.run(hoyolab.app_login(client, "a@b.c", "pw", device_id="dev"))
    assert result.stoken == "v2_ST" and client.cookies["ltuid_v2"] == "1"
    assert client.sent_headers["x-rpc-device_id"] == "dev"


def test_app_login_without_a_token_asks_for_the_extra_step(caplog):
    import asyncio

    reply = _FakeResponse(
        {
            "retcode": 0,
            "message": "OK",
            "data": {"token": None, "user_info": None, "verify_info": {"ticket": "SECRET-T"}},
        }
    )
    with pytest.raises(SourceError) as err:
        asyncio.run(hoyolab.app_login(_FakeAppClient(reply), "a@b.c", "pw", device_id="d"))
    assert err.value.code == "login_extra_step"
    logged = caplog.text
    assert "verify_info" in logged and "SECRET-T" not in logged  # shape only, never values


def test_app_login_email_check_by_header():
    import asyncio
    import json as _json

    ticket = {"verify_str": {"ticket": "t", "verify_type": "email"}, "risk_ticket": "r"}
    reply = _FakeResponse(
        {"retcode": 0, "data": {"token": None}}, {"x-rpc-verify": _json.dumps(ticket)}
    )
    result = asyncio.run(hoyolab.app_login(_FakeAppClient(reply), "a@b.c", "pw", device_id="d"))
    assert type(result).__name__ == "ActionTicket"


def test_login_reuses_the_profiles_device(fake_auth):
    client = fake_auth([AppLoginResult(**LOGIN_COOKIES), AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="dev-1"))
    run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="dev-1"))
    assert [c[1] for c in client.calls if c[0] == "login"] == ["dev-1", "dev-1"]


def test_profile_keeps_one_login_device(client):
    from sqlmodel import Session

    from app.storage import repository as repo
    from app.storage.db import get_engine

    with Session(get_engine()) as s:
        profile = repo.ensure_local_profile(s)
        ids = iter(["first", "second"])
        assert repo.login_device_id(s, profile, lambda: next(ids)) == "first"
        assert repo.login_device_id(s, profile, lambda: next(ids)) == "first"


def _ticket(n: str) -> ActionTicket:
    return ActionTicket(
        risk_ticket=f"rt{n}", verify_str=json.dumps({"ticket": f"tk{n}", "verify_type": "email"})
    )


def test_retry_reuses_the_code_already_emailed(fake_auth):
    # A friend starts over (page reload) after HoYoverse emailed a code: no second email.
    client = fake_auth([_ticket("1"), _ticket("2"), AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    first = run(hoyolab.login_step(flows, "Me@Example.com ", PASSWORD, device_id="dev-1"))
    assert first.status == "email_code" and first.note is None
    again = run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="dev-1"))
    assert again.status == "email_code" and "already emailed" in again.note
    assert [c[0] for c in client.calls].count("send_email") == 1
    done = run(
        hoyolab.login_step(
            flows,
            "me@example.com",
            PASSWORD,
            flow_id=again.flow_id,
            email_code="123456",
            device_id="dev-1",
        )
    )
    assert done.status == "linked"
    assert client.calls[-1][3].risk_ticket == "rt1"  # signed in with the ticket the code was for


def test_too_many_codes_pauses_asking_for_that_account(fake_auth):
    client = fake_auth([_ticket("1")])

    async def refuse(ticket, *, mmt_result=None):
        client.calls.append(("send_email", mmt_result))
        raise genshin.errors.VerificationCodeRateLimited({"retcode": -3206}, "too many")

    client._send_verification_email = refuse
    now = [1000.0]
    flows = hoyolab.LoginFlows(clock=lambda: now[0])
    with pytest.raises(SourceError) as err:
        run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="dev-1"))
    assert err.value.code == "code_rate_limited" and "browser helper" in err.value.message
    assert "12 hours" in err.value.message
    calls = len(client.calls)
    now[0] += 6 * 3600
    with pytest.raises(SourceError) as err:  # hours later, a retry still doesn't reach HoYoverse
        run(hoyolab.login_step(flows, "ME@example.com", PASSWORD, device_id="dev-1"))
    assert err.value.code == "code_rate_limited" and len(client.calls) == calls
    assert "6 hours" in err.value.message
    now[0] += 6 * 3600 + 1  # after the pause HoYoverse may be asked again
    client.script.append(AppLoginResult(**LOGIN_COOKIES))
    assert run(hoyolab.login_step(flows, "me@example.com", PASSWORD)).status == "linked"


def test_wrong_code_keeps_the_login_and_its_code(fake_auth):
    client = fake_auth([_ticket("1"), AppLoginResult(**LOGIN_COOKIES)])
    tries = []

    async def check(code, ticket):
        tries.append(code)
        if code != "123456":
            raise genshin.errors.GenshinException({"retcode": -3205}, "bad code")

    client._verify_email = check
    flows = hoyolab.LoginFlows()
    step = run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="dev-1"))
    with pytest.raises(SourceError) as err:
        run(
            hoyolab.login_step(
                flows, "me@example.com", PASSWORD, flow_id=step.flow_id, email_code="000000"
            )
        )
    assert err.value.code == "code_wrong"
    done = run(
        hoyolab.login_step(
            flows, "me@example.com", PASSWORD, flow_id=step.flow_id, email_code="123456"
        )
    )
    assert done.status == "linked" and tries == ["000000", "123456"]
    assert [c[0] for c in client.calls].count("send_email") == 1  # the typo cost no email


def test_new_codes_wait_and_stop_at_three_a_day(fake_auth):
    client = fake_auth([_ticket(str(n)) for n in range(10)])
    now = [1000.0]
    flows = hoyolab.LoginFlows(clock=lambda: now[0])

    def emails():
        return [c[0] for c in client.calls].count("send_email")

    def ask_new():
        return run(hoyolab.login_step(flows, "me@example.com", PASSWORD, new_code=True))

    first = run(hoyolab.login_step(flows, "me@example.com", PASSWORD))
    with pytest.raises(SourceError) as err:  # minutes later: no second email yet
        ask_new()
    assert err.value.code == "code_recent" and emails() == 1
    assert flows.recent_code(flows.account_key("me@example.com"))  # the first code still works
    assert first.flow_id in flows._flows
    for expected in (2, 3):
        now[0] += hoyolab.CODE_REUSE_SECONDS + 1
        assert ask_new().status == "email_code" and emails() == expected
    now[0] += hoyolab.CODE_REUSE_SECONDS + 1
    with pytest.raises(SourceError) as err:
        ask_new()
    assert err.value.code == "code_rate_limited" and emails() == 3
    assert "3 codes" in err.value.message
    now[0] += hoyolab.DAY_SECONDS  # a day later the account may get codes again
    assert ask_new().status == "email_code" and emails() == 4


def test_code_limits_survive_a_restart(fake_auth):
    client = fake_auth([_ticket("1"), _ticket("2"), _ticket("3")])
    guard = hoyolab.MemoryGuard()  # stands in for the database
    now = [1000.0]
    before = hoyolab.LoginFlows(clock=lambda: now[0], guard=guard)
    run(hoyolab.login_step(before, "me@example.com", PASSWORD))
    after = hoyolab.LoginFlows(clock=lambda: now[0], guard=guard)  # the app restarted
    with pytest.raises(SourceError) as err:
        run(hoyolab.login_step(after, "me@example.com", PASSWORD))
    assert err.value.code == "code_recent"
    assert [c[0] for c in client.calls].count("send_email") == 1


def test_a_recent_code_is_reused_from_another_browser(fake_auth):
    client = fake_auth([_ticket("1"), _ticket("2"), AppLoginResult(**LOGIN_COOKIES)])
    flows = hoyolab.LoginFlows()
    run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="laptop"))
    phone = run(hoyolab.login_step(flows, "me@example.com", PASSWORD, device_id="phone"))
    assert "already emailed" in phone.note
    done = run(
        hoyolab.login_step(
            flows,
            "me@example.com",
            PASSWORD,
            flow_id=phone.flow_id,
            email_code="123456",
            device_id="phone",
        )
    )
    assert done.status == "linked"
    # Finished on the device the code was for, with its ticket; one email in all.
    assert client.calls[-1][1] == "laptop" and client.calls[-1][3].risk_ticket == "rt1"
    assert [c[0] for c in client.calls].count("send_email") == 1


def test_code_limits_are_kept_in_the_database(client):
    from datetime import UTC, datetime, timedelta

    from sqlmodel import Session, select

    from app.services.login_guard import DbLoginGuard, prune_login_guards
    from app.storage.db import get_engine
    from app.storage.models import LoginGuard

    flows = client.app.state.login_flows
    assert isinstance(flows.guard, DbLoginGuard)
    key = hoyolab.LoginFlows.account_key("me@example.com")
    flows.guard.put(key, {"codes": [1.0], "paused_until": 2.0})
    assert flows.guard.get(key) == {"codes": [1.0], "paused_until": 2.0}
    with Session(get_engine()) as s:
        rows = s.exec(select(LoginGuard)).all()
    # Neither the address nor its plain hash is stored.
    assert len(rows) == 1 and rows[0].account_hash != key and "example" not in rows[0].data
    prune_login_guards(datetime.now(UTC) + timedelta(days=3))
    assert flows.guard.get(key) == {}
