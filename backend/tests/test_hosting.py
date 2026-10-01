"""The hosted (friends) site: private profiles, rate limits, size cap, headers."""

import re
from dataclasses import replace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_enka import SHOWCASE

from app.hosting import Limit, RateLimiter
from app.main import create_app
from app.secret_box import SecretBox
from app.settings import settings
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import Profile


@pytest.fixture
def hosted(tmp_path, fake):
    cfg = replace(
        settings,
        mode="hosted",
        db_path=tmp_path / "hosted.db",
        frontend_dir=tmp_path / "no-frontend",
        hoyo_min_interval=0,
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
        gamedata_dir=tmp_path / "gamedata",
        client_ip_header="cf-connecting-ip",
        max_body_mb=1,
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    with TestClient(create_app(cfg, http=http, secret_box=SecretBox(Fernet.generate_key()))) as c:
        yield c


def new_key(client, ip="203.0.113.1") -> str:
    r = client.post("/api/profile", headers={"CF-Connecting-IP": ip})
    assert r.status_code == 200, r.text
    return r.json()["key"]


def test_every_visitor_has_a_private_profile(hosted, fake):
    assert hosted.get("/api/accounts").status_code == 401
    assert hosted.get("/api/accounts", headers={"X-Profile-Key": "made-up"}).status_code == 401
    alice, bob = new_key(hosted), new_key(hosted)
    fake.enka["700000001"] = (200, SHOWCASE)
    r = hosted.post("/api/enka/700000001", headers={"X-Profile-Key": alice})
    assert r.status_code == 200, r.text
    assert [
        a["uid"] for a in hosted.get("/api/accounts", headers={"X-Profile-Key": alice}).json()
    ] == ["700000001"]
    # Bob can't see or read Alice's account, even knowing the UID.
    assert hosted.get("/api/accounts", headers={"X-Profile-Key": bob}).json() == []
    assert (
        hosted.get("/api/accounts/700000001/characters", headers={"X-Profile-Key": bob}).status_code
        == 404
    )


def test_profile_keys_are_stored_hashed(hosted):
    key = new_key(hosted)
    with Session(get_engine()) as s:
        assert repo.profile_by_key(s, key) is not None
        stored = [p.key_hash for p in s.exec(select(Profile)).all()]
    assert key not in stored and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in stored)


def test_rate_limits_are_per_visitor(hosted):
    for _ in range(10):
        new_key(hosted, ip="198.51.100.7")
    r = hosted.post("/api/profile", headers={"CF-Connecting-IP": "198.51.100.7"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert r.json()["code"] == "rate_limited"
    new_key(hosted, ip="198.51.100.8")  # someone else is unaffected


def test_uploads_are_capped(hosted):
    key = new_key(hosted)
    big = b"x" * (1024 * 1024 + 10)
    r = hosted.post(
        "/api/imports/uigf",
        headers={"X-Profile-Key": key},
        files={"file": ("big.json", big, "application/json")},
    )
    assert r.status_code == 413


def test_headers_and_local_only_features(hosted):
    r = hosted.get("/api/meta")
    assert r.json()["mode"] == "hosted" and r.json()["extension_dir"] is None
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY" and "Strict-Transport-Security" in r.headers
    assert hosted.get("/api/docs").status_code == 404
    assert hosted.post("/api/gamedata/refresh").status_code == 403


def test_feedback_is_stored(hosted):
    key = new_key(hosted)
    r = hosted.post(
        "/api/feedback",
        headers={"X-Profile-Key": key},
        json={"message": "The pity looks off", "page": "/u/1/", "contact": "discord: me"},
    )
    assert r.status_code == 204
    with Session(get_engine()) as s:
        [f] = repo.recent_feedback(s)
    assert f.message == "The pity looks off" and f.contact == "discord: me"


def test_rate_limiter_window_slides():
    now = [0.0]
    limiter = RateLimiter((Limit("x", "POST", re.compile("^/x"), 2, 60),), clock=lambda: now[0])
    assert limiter.check("POST", "/x", "a") is None
    assert limiter.check("POST", "/x", "a") is None
    assert limiter.check("POST", "/x", "a") == 61
    assert limiter.check("GET", "/x", "a") is None  # other methods aren't limited by this rule
    now[0] = 61
    assert limiter.check("POST", "/x", "a") is None


def test_local_mode_is_not_rate_limited(client):
    for _ in range(15):
        assert client.post("/api/profile").status_code == 200


def test_icon_proxy_only_fetches_icons_the_game_data_knows(client, fake):
    assert client.get("/api/icons/UI_Not_A_Real_Icon.png").status_code == 404
    assert client.get("/api/icons/..%2Fsecrets.png").status_code == 404
    assert fake.enka_calls == 0  # refused without downloading anything
    client.get("/api/icons/UI_AvatarIcon_Diluc.png")  # known: the proxy tries upstream
    assert fake.enka_calls == 1


def test_our_crashes_dont_count_against_the_visitor(hosted, monkeypatch):
    from app.sources import hoyolab

    async def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(hoyolab, "login_step", broken)
    key = new_key(hosted, ip="192.0.2.50")
    headers = {"X-Profile-Key": key, "CF-Connecting-IP": "192.0.2.50"}
    hosted_raise = TestClient(hosted.app, raise_server_exceptions=False)
    for _ in range(3):
        r = hosted_raise.post(
            "/api/link/login", headers=headers, json={"account": "a@b.c", "password": "x"}
        )
        assert r.status_code == 500
        assert r.json()["code"] == "server_error" and "Report a problem" in r.json()["message"]
    limiter = hosted.app.state.rate_limiter
    assert not limiter.hits.get(("login", "192.0.2.50"))  # refunded


def test_helper_can_read_too_many_tries(hosted):
    # The helper posts from its own page, so even refusals need the open CORS header, or it
    # only sees "couldn't reach the site".
    hosted.app.state.rate_limiter.limits = (
        Limit("login", "POST", re.compile(r"^/api/link/helper$"), 1, 3600),
    )
    body = '{"code": "ABCDEFGHJK", "cookies": "ltuid_v2=1"}'
    first = hosted.post("/api/link/helper", content=body, headers={"Content-Type": "text/plain"})
    assert first.headers["access-control-allow-origin"] == "*"
    second = hosted.post("/api/link/helper", content=body, headers={"Content-Type": "text/plain"})
    assert second.status_code == 429
    assert second.headers["access-control-allow-origin"] == "*"
    # Other routes don't get it.
    assert "access-control-allow-origin" not in hosted.get("/api/meta").headers
