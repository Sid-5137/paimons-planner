"""Things that went wrong, or could have: failed syncs, half answers, odd uploads."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fake_hoyo import UID
from fastapi.testclient import TestClient
from sqlmodel import Session
from test_accounts import new_visitor, site  # noqa: F401  (fixture)
from test_linking import PROGRESS, linked_client  # noqa: F401  (fixture)

from app import hosting
from app.api import views
from app.gamedata.catalog import Catalog
from app.hosting import RateLimiter
from app.main import create_app
from app.pity.config import Track
from app.pity.engine import EngineInputs, TrackState
from app.pity.schedule import next_version_name
from app.services import linking
from app.services.balance import compute_balance
from app.services.scheduler import sync_due_links
from app.settings import REPO_DIR, settings
from app.sources import hoyolab
from app.sources.common import SourceError
from app.sources.enka import traveler_element
from app.sources.uigf import parse_uigf
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import HoyolabLink, ImportRun

COOKIES = "ltoken_v2=v2_A; ltuid_v2=1; cookie_token_v2=v2_B; account_id_v2=1; account_mid_v2=m"


@pytest.fixture(scope="module")
def catalog():
    return Catalog.load(REPO_DIR / "data")


# --- Syncing ------------------------------------------------------------------------------


@pytest.mark.parametrize("error", [TimeoutError(), KeyError("list"), RuntimeError("new shape")])
def test_a_sync_that_breaks_says_so_and_waits_its_turn(linked_client, monkeypatch, error):  # noqa: F811
    """It used to leave no trace and try again every 5 minutes, for ever."""
    c = linked_client

    async def broken(*args, **kwargs):
        raise error

    monkeypatch.setattr(hoyolab, "wish_authkey", broken)
    monkeypatch.setattr(hoyolab, "fetch_roster", broken)
    c.post("/api/link/cookies", json={"cookies": COOKIES})
    assert c.portal.call(sync_due_links, c.app, 6.0) == 1
    with Session(get_engine()) as s:
        link = s.get(HoyolabLink, 1)
        assert link.last_sync_at is not None and "try again" in link.last_error
    assert c.portal.call(sync_due_links, c.app, 6.0) == 0  # not due again


def test_one_broken_step_does_not_stop_the_others(linked_client, monkeypatch):  # noqa: F811
    c = linked_client

    async def broken(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(hoyolab, "fetch_roster", broken)
    link = c.post("/api/link/cookies", json={"cookies": COOKIES}).json()["link"]
    run = c.post(f"/api/link/{link['id']}/sync").json()["id"]
    body = c.get(f"/api/imports/{run}").json()
    assert body["status"] == "done" and body["added"] == 80  # the wishes still came in
    assert body["error"]["code"] == "sync_failed"


def test_a_login_we_cannot_read_is_reported_once(linked_client):  # noqa: F811
    c = linked_client
    c.post("/api/link/cookies", json={"cookies": COOKIES})
    with Session(get_engine()) as s:
        link = s.get(HoyolabLink, 1)
        link.cookies_encrypted = "not ours"
        s.add(link)
        s.commit()
    assert c.portal.call(sync_due_links, c.app, 6.0) == 1
    assert c.portal.call(sync_due_links, c.app, 6.0) == 0


def test_a_failed_chronicle_read_keeps_what_we_had(linked_client, monkeypatch):  # noqa: F811
    c = linked_client
    link = c.post("/api/link/cookies", json={"cookies": COOKIES}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")

    async def down(cookies, uid):
        raise SourceError("hoyolab_error", "HoYoLAB is busy.")

    async def half(cookies, uid):
        return {"fetched_at": "x", "abyss": None, "abyss_error": "busy", "theater": {"acts": [1]}}

    with Session(get_engine()) as s:
        account_id = s.get(HoyolabLink, 1) and repo.link_accounts(s, 1)[0].id
        repo.save_played(s, account_id, json.dumps({"abyss": {"teams": [1]}, "theater": None}))
    monkeypatch.setattr(hoyolab, "fetch_progress", down)
    monkeypatch.setattr(hoyolab, "fetch_played_teams", half)
    c.post(f"/api/link/{link['id']}/sync")
    with Session(get_engine()) as s:
        row = repo.get_progress(s, account_id)
        assert json.loads(row.data)["regions"] == PROGRESS["regions"]
        assert datetime.now(UTC) - row.fetched_at.replace(tzinfo=UTC) < timedelta(minutes=1)
        played = json.loads(repo.get_played(s, account_id).data)
        assert played["abyss"] == {"teams": [1]} and "abyss_error" not in played
        assert played["theater"] == {"acts": [1]}  # what did come through is kept

    # A chronicle the player has hidden is still said so.
    async def hidden(cookies, uid):
        raise SourceError("hidden", "Turn on your Battle Chronicle.")

    monkeypatch.setattr(hoyolab, "fetch_progress", hidden)
    c.post(f"/api/link/{link['id']}/sync")
    with Session(get_engine()) as s:
        assert "error" in json.loads(repo.get_progress(s, account_id).data)


def test_a_slow_hoyolab_does_not_hold_a_page_up(linked_client, monkeypatch):  # noqa: F811
    c = linked_client
    link = c.post("/api/link/cookies", json={"cookies": COOKIES}).json()["link"]
    c.post(f"/api/link/{link['id']}/sync")
    monkeypatch.setattr(linking, "ON_DEMAND_SECONDS", 0.05)

    async def hang(*args, **kwargs):
        await asyncio.sleep(30)

    monkeypatch.setattr(hoyolab, "fetch_status", hang)
    monkeypatch.setattr("app.api.linking.STATUS_MAX_AGE_SECONDS", -1)
    r = c.get(f"/api/accounts/{UID}/status")
    assert r.status_code == 200 and r.json()["notes"]["resin"] == 120  # the saved copy


def test_imports_cut_off_by_a_restart_are_closed(client):
    profile = client.get("/api/profile")
    assert profile.status_code == 200
    with Session(get_engine()) as s:
        run_id = repo.create_import_run(s, "local", "api").id
        assert repo.close_interrupted_runs(s) == 1
        run = s.get(ImportRun, run_id)
        assert run.status == "error" and "try again" in run.error_message
        assert repo.close_interrupted_runs(s) == 0


# --- What people see ----------------------------------------------------------------------


def test_fate_points_go_when_their_banner_ends(catalog):
    game = catalog.for_region(8)
    ended = game.banner("7.1-1-302").end

    def points(now, fate):
        st = TrackState(track=Track.WEAPON, total_pulls=1, fate_points=fate)
        st.banner_id = "7.1-1-302"
        view = views.track_view(Track.WEAPON, st, game, EngineInputs(), catalog, now)
        return view["fate_points"]

    assert points(ended - timedelta(hours=1), 1) == 1
    assert points(ended + timedelta(hours=1), 1) == 0
    assert points(ended - timedelta(hours=1), None) is None
    assert points(ended + timedelta(hours=1), None) == 0  # a new banner starts at 0


def test_what_you_told_us_counts_before_your_first_wish(linked_client):  # noqa: F811
    c = linked_client
    c.post("/api/link/cookies", json={"cookies": COOKIES})
    body = {"history_complete": False, "guarantee": "yes", "radiance": 2}
    r = c.put(f"/api/accounts/{UID}/tracks/character", json=body)
    track = next(t for t in r.json()["tracks"] if t["track"] == "character")
    assert track["total_pulls"] == 0 and track["guarantee"] == "yes"
    assert track["radiance"]["value"] == 2 and track["stats"] is None


def test_no_balance_is_made_up_without_a_log():
    none = compute_balance([], None, None, full_history=True)
    assert none.value is None and none.needs_anchor
    # Someone who never bought Genesis Crystals really has none.
    assert compute_balance([], None, None, full_history=True, log_read=True).value == 0


def test_a_wish_file_in_another_language(catalog):
    qiqi = {"id": "1", "gacha_type": "301", "time": "2026-01-01 00:00:00", "rank_type": "5"}
    qiqi |= {"item_id": catalog.items["Qiqi"].id, "name": "七七", "item_type": "角色"}
    odd = {**qiqi, "id": "2", "item_id": "", "name": "x", "rank_type": "five"}
    doc = {
        "info": {"version": "v4.0"},
        "hk4e": [{"uid": "800000001", "timezone": 8, "list": [qiqi, odd, "junk"]}, "junk"],
    }
    (acc,) = parse_uigf(json.dumps(doc).encode(), catalog)
    assert [(w.name, w.item_type, w.rank) for w in acc.wishes] == [("Qiqi", "Character", 5)]
    assert acc.skipped == 2


def test_a_mistyped_uid_leaves_nothing_behind(site):  # noqa: F811
    _, public = site
    me = new_visitor(public)
    assert public.post("/api/enka/799999999", headers=me).status_code == 400
    assert public.get("/api/accounts", headers=me).json() == []


@pytest.mark.parametrize(
    ("depot", "element"),
    [
        (504, "Anemo"),
        (704, "Anemo"),
        (505, "Cryo"),
        (705, "Cryo"),
        (707, "Electro"),
        (0, "Anemo"),
    ],
)
def test_the_travelers_element(depot, element):
    assert traveler_element(depot) == element


def test_version_names_roll_over():
    assert next_version_name("7.2") == "7.3"
    assert next_version_name("7.8") == "8.0"


# --- Protection ---------------------------------------------------------------------------


def test_uploads_without_a_length_are_refused_on_the_public_site(site):  # noqa: F811
    _, public = site

    def chunks():
        yield b"x" * 100

    r = public.post("/api/feedback", content=chunks(), headers=new_visitor(public))
    assert r.status_code == 411 and r.json()["code"] == "length_required"


def test_other_sites_cannot_use_the_owners_address(site):  # noqa: F811
    owner, public = site
    assert owner.get("/api/accounts", headers={"host": "evil.example"}).status_code == 403
    assert owner.get("/api/accounts", headers={"host": "localhost:8800"}).status_code == 200
    assert owner.get("/api/accounts", headers={"host": "[::1]:8000"}).status_code == 200

    def delete_me(origin):
        return owner.post("/api/profile/deletion", headers={"origin": origin}).status_code

    assert delete_me("https://evil.example") == 403
    assert delete_me("null") == 403
    assert delete_me("http://localhost:5173") != 403
    # The public site is for everyone, whatever its address.
    assert public.get("/api/meta", headers={"host": "planner.example"}).status_code == 200


def test_the_rate_limiter_forgets_idle_visitors(monkeypatch):
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    monkeypatch.setattr(hosting, "VISITORS_KEPT", 100)
    for i in range(150):
        limiter.check("GET", "/api/meta", f"visitor {i}")
    assert len(limiter.hits) == 150  # all of them just now
    now[0] = 2 * hosting.HOUR
    limiter.check("GET", "/api/meta", "new")
    assert len(limiter.hits) == 1


def test_link_checkers_may_ask_for_headers_only(tmp_path):
    (tmp_path / "_app").mkdir()
    (tmp_path / "index.html").write_text("<p>hi</p>", encoding="utf-8")
    app = create_app(replace(settings, frontend_dir=tmp_path, mode="hosted"))
    assert TestClient(app).head("/").status_code == 200
