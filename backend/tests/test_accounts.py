"""Accounts on the public site: usernames, logging back in, and "delete my account"."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.main import create_app
from app.secret_box import SecretBox
from app.serve import OWNER, PUBLIC, Tagged
from app.services.cleanup import purge_due_profiles
from app.settings import settings
from app.sources import hoyolab
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import Profile

COOKIES = (
    "ltoken_v2=v2_A; ltuid_v2=4242; cookie_token_v2=v2_B; account_id_v2=4242; account_mid_v2=m"
)


@pytest.fixture
def site(tmp_path, fake, monkeypatch):
    """(owner client, public client) on one app, with HoYoLAB faked."""

    async def accounts(cookies):
        return [{"uid": "700000009", "nickname": "SecretName", "level": 40}]

    monkeypatch.setattr(hoyolab, "genshin_accounts", accounts)
    cfg = replace(
        settings,
        mode="hosted",
        db_path=tmp_path / "planner.db",
        frontend_dir=tmp_path / "no-frontend",
        hoyo_min_interval=0,
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
        gamedata_dir=tmp_path / "gamedata",
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    app = create_app(cfg, http=http, secret_box=SecretBox(Fernet.generate_key()))
    with TestClient(Tagged(app, OWNER)) as owner:
        yield owner, TestClient(Tagged(app, PUBLIC))


def new_visitor(public) -> dict[str, str]:
    return {"X-Profile-Key": public.post("/api/profile").json()["key"]}


def test_username_is_set_once_and_checked(site):
    _, public = site
    me = new_visitor(public)
    assert public.get("/api/profile", headers=me).json()["username"] is None
    r = public.put("/api/profile", json={"username": "  Lumine   fan "}, headers=me)
    assert r.json()["username"] == "Lumine fan"
    assert public.put("/api/profile", json={"username": "x"}, headers=me).status_code == 422
    assert public.put("/api/profile", json={"username": "<b>hi</b>"}, headers=me).status_code == 422


def test_logging_in_again_brings_the_planner_back(site):
    _, public = site
    first = new_visitor(public)
    public.put("/api/profile", json={"username": "Aether"}, headers=first)
    r = public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=first)
    assert r.json()["status"] == "linked" and "signed_in_key" not in r.json()["link"]

    # Logged out (a fresh browser profile), then logs in with the same HoYoverse account.
    second = new_visitor(public)
    r = public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=second)
    key = r.json()["link"]["signed_in_key"]
    back = {"X-Profile-Key": key}
    assert public.get("/api/profile", headers=back).json()["username"] == "Aether"
    assert [a["uid"] for a in public.get("/api/accounts", headers=back).json()] == ["700000009"]
    # The first device's key still works too.
    assert public.get("/api/profile", headers=first).json()["username"] == "Aether"
    assert public.get("/api/accounts", headers=second).json() == []  # nothing moved there


def test_someone_elses_account_number_opens_nothing(site, monkeypatch):
    """HoYoLAB ids are public: typing a friend's id into your own cookies must not sign you in
    to their planner. Only the UIDs HoYoverse returns for the login say who it is."""
    _, public = site
    victim = new_visitor(public)
    public.put("/api/profile", json={"username": "Victim"}, headers=victim)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=victim)

    async def attackers(cookies):
        return [{"uid": "800000001", "nickname": "Mallory", "level": 60}]

    monkeypatch.setattr(hoyolab, "genshin_accounts", attackers)
    attacker = new_visitor(public)
    # Their own token with the victim's id everywhere.
    stolen_id = COOKIES.replace("v2_A", "v2_mallory").replace("v2_B", "v2_mallory")
    r = public.post("/api/link/cookies", json={"cookies": stolen_id}, headers=attacker)
    assert "signed_in_key" not in r.json().get("link", {})
    # Cookies from two different accounts are refused outright.
    mixed = COOKIES.replace("ltuid_v2=4242", "ltuid_v2=9999")
    r = public.post("/api/link/cookies", json={"cookies": mixed}, headers=new_visitor(public))
    assert r.status_code == 400 and r.json()["code"] == "bad_cookies"
    # The victim's planner is untouched.
    uids = [a["uid"] for a in public.get("/api/accounts", headers=victim).json()]
    assert uids == ["700000009"]


def test_a_uid_someone_only_looked_up_is_not_their_login(site, fake, monkeypatch):
    """A friend's planner that merely lists your UID (looked up, not logged in) isn't yours."""
    _, public = site
    from test_enka import SHOWCASE

    friend = new_visitor(public)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=friend)
    fake.enka["700000010"] = (200, SHOWCASE)
    public.post("/api/enka/700000010", headers=friend)

    async def mine(cookies):
        return [{"uid": "700000010", "nickname": "Me", "level": 50}]

    monkeypatch.setattr(hoyolab, "genshin_accounts", mine)
    me = new_visitor(public)
    r = public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=me)
    assert "signed_in_key" not in r.json()["link"]


def test_a_profile_with_its_own_data_is_not_taken_over(site, fake):
    _, public = site
    first = new_visitor(public)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=first)
    busy = new_visitor(public)
    public.put("/api/profile", json={"username": "Busy"}, headers=busy)
    from test_enka import SHOWCASE

    fake.enka["700000010"] = (200, SHOWCASE)
    public.post("/api/enka/700000010", headers=busy)
    r = public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=busy)
    assert "signed_in_key" not in r.json()["link"]  # linked into the profile they're using


def test_the_owners_planner_is_never_handed_out(site):
    owner, public = site
    assert owner.post("/api/link/cookies", json={"cookies": COOKIES}).json()["status"] == "linked"
    visitor = new_visitor(public)
    r = public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=visitor)
    assert "signed_in_key" not in r.json()["link"]
    assert owner.get("/api/accounts").json()  # the owner's data stays the owner's


def test_helper_login_hands_the_key_to_the_waiting_page(site):
    _, public = site
    first = new_visitor(public)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=first)

    page = new_visitor(public)  # logged out, now linking with the helper
    code = public.post("/api/link/helper-code", headers=page).json()["code"]
    r = public.post(
        "/api/link/helper",
        content=json.dumps({"code": code, "cookies": COOKIES}),
        headers={"Content-Type": "text/plain"},
    )
    assert r.status_code == 200 and "signed_in_key" not in r.json()["link"]  # not for the helper
    key = public.get("/api/link/handoff", headers=page).json()["key"]
    assert public.get("/api/accounts", headers={"X-Profile-Key": key}).json()
    assert public.get("/api/link/handoff", headers=page).json()["key"] is None  # once only


def test_delete_my_account_waits_seven_days_and_can_be_cancelled(site):
    _, public = site
    me = new_visitor(public)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=me)
    when = public.post("/api/profile/deletion", headers=me).json()["delete_after"]
    days = (datetime.fromisoformat(when) - datetime.now(UTC)) / timedelta(days=1)
    assert 6.9 < days <= 7
    assert public.delete("/api/profile/deletion", headers=me).json()["delete_after"] is None

    public.post("/api/profile/deletion", headers=me)
    with Session(get_engine()) as s:
        assert repo.profiles_pending_deletion(s)  # auto-sync skips these
    assert purge_due_profiles(datetime.now(UTC) + timedelta(days=6)) == 0
    assert public.get("/api/accounts", headers=me).json()  # still there on day 6
    assert purge_due_profiles(datetime.now(UTC) + timedelta(days=7, minutes=1)) == 1
    with Session(get_engine()) as s:
        assert s.get(Profile, "local") is None or not repo.list_accounts(s, "local")
        assert not repo.all_links(s)
    # Gone for good: the old key no longer opens anything.
    assert public.get("/api/accounts", headers=me).status_code == 401


def test_admin_shows_usernames_not_game_names(site):
    owner, public = site
    me = new_visitor(public)
    public.put("/api/profile", json={"username": "Paimon fan"}, headers=me)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=me)
    admin = owner.get("/api/admin")
    assert [p["name"] for p in admin.json()["people"]] == ["Paimon fan"]  # no empty admin row
    assert "SecretName" not in admin.text and "700000009" not in admin.text
    assert "No name yet" not in admin.text


def test_admin_tags_people_who_have_not_chosen_a_name(site, fake):
    owner, public = site
    from test_enka import SHOWCASE

    fake.enka["700000011"] = (200, SHOWCASE)
    me = new_visitor(public)
    public.post("/api/enka/700000011", headers=me)
    person = owner.get("/api/admin").json()["people"][0]
    assert person["name"].startswith("Visitor ") and person["named"] is False


def test_owner_can_make_a_public_profile_an_admin_with_a_passcode(site):
    owner, public = site
    zoro = new_visitor(public)
    public.put("/api/profile", json={"username": "zoro"}, headers=zoro)
    public.post("/api/link/cookies", json={"cookies": COOKIES}, headers=zoro)
    pid = owner.get("/api/admin").json()["people"][0]["id"]

    # Only the owner's address can grant it, and the passcode must be long enough.
    assert (
        public.post(
            f"/api/admin/people/{pid}/admin", json={"passcode": "x" * 12}, headers=zoro
        ).status_code
        == 403
    )
    assert (
        owner.post(f"/api/admin/people/{pid}/admin", json={"passcode": "short"}).status_code == 422
    )
    assert owner.post(
        f"/api/admin/people/{pid}/admin", json={"passcode": "a long passcode"}
    ).json() == {"ok": True}
    assert public.get("/api/profile", headers=zoro).json()["is_admin"] is True

    # The profile key alone doesn't open the console; the passcode does.
    assert public.get("/api/admin", headers=zoro).status_code == 403
    wrong = public.post("/api/admin/session", json={"passcode": "nope"}, headers=zoro)
    assert wrong.status_code == 403
    token = public.post(
        "/api/admin/session", json={"passcode": "a long passcode"}, headers=zoro
    ).json()["token"]
    both = {**zoro, "X-Admin-Session": token}
    admin = public.get("/api/admin", headers=both)
    assert admin.status_code == 200 and admin.json()["access"] == "admin"
    assert public.post("/api/admin/backup", headers=both).status_code == 200

    # The token is bound to zoro's key, and owner-only actions stay owner-only.
    stranger = new_visitor(public)
    assert (
        public.get("/api/admin", headers={**stranger, "X-Admin-Session": token}).status_code == 403
    )
    assert public.post("/api/profile/phone-link", headers=both).status_code == 403
    assert (
        public.post(
            f"/api/admin/people/{pid}/admin", json={"passcode": "y" * 12}, headers=both
        ).status_code
        == 403
    )

    # Revoking ends the session at once; locking ends it too.
    assert owner.delete(f"/api/admin/people/{pid}/admin").status_code == 204
    assert public.get("/api/admin", headers=both).status_code == 403
    assert public.get("/api/profile", headers=zoro).json()["is_admin"] is False


def test_non_admins_cannot_get_an_admin_session(site):
    _, public = site
    me = new_visitor(public)
    r = public.post("/api/admin/session", json={"passcode": "anything at all"}, headers=me)
    assert r.status_code == 403


def test_admin_session_lock_and_expiry():
    from app.services.admin_access import AdminSessions, check_passcode, hash_passcode

    stored = hash_passcode("correct horse")
    assert check_passcode("correct horse", stored) and not check_passcode("wrong", stored)
    assert "correct horse" not in stored
    now = [0.0]
    sessions = AdminSessions(clock=lambda: now[0])
    token = sessions.create("p1")
    assert sessions.profile_for(token) == "p1"
    now[0] += 12 * 3600 + 1
    assert sessions.profile_for(token) is None
    token = sessions.create("p1")
    sessions.drop(token)
    assert sessions.profile_for(token) is None
