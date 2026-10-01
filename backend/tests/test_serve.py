"""One process for the owner and the friends' site (app.serve): the address decides the mode."""

from dataclasses import replace

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from test_enka import SHOWCASE

from app.main import create_app
from app.secret_box import SecretBox
from app.serve import OWNER, PUBLIC, Tagged
from app.settings import settings


@pytest.fixture
def both(tmp_path, fake):
    """(owner client, friends' client) on one app and one database, like app.serve runs it."""
    cfg = replace(
        settings,
        mode="hosted",  # what host.cmd sets: anything untagged is treated as the public site
        db_path=tmp_path / "planner.db",
        frontend_dir=tmp_path / "no-frontend",
        hoyo_min_interval=0,
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
        gamedata_dir=tmp_path / "gamedata",
        client_ip_header="cf-connecting-ip",
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    app = create_app(cfg, http=http, secret_box=SecretBox(Fernet.generate_key()))
    with TestClient(Tagged(app, OWNER)) as owner:  # runs startup once, as the owner's server does
        yield owner, TestClient(Tagged(app, PUBLIC))


def test_owner_address_needs_no_key_and_the_public_one_does(both):
    owner, public = both
    assert owner.get("/api/meta").json()["mode"] == "local"
    assert owner.get("/api/accounts").status_code == 200
    assert public.get("/api/meta").json()["mode"] == "hosted"
    assert public.get("/api/accounts").status_code == 401
    # Headers can't make a visitor the owner: only the address they came in on does.
    assert public.get("/api/accounts", headers={"X-PP-Mode": "local"}).status_code == 401


def test_friends_and_owner_share_one_database_but_not_data(both, fake):
    owner, public = both
    fake.enka["700000001"] = (200, SHOWCASE)
    key = public.post("/api/profile").json()["key"]
    assert public.post("/api/enka/700000001", headers={"X-Profile-Key": key}).status_code == 200
    assert [a["uid"] for a in public.get("/api/accounts", headers={"X-Profile-Key": key}).json()]
    assert owner.get("/api/accounts").json() == []


def test_only_the_owner_gets_owner_features(both, tmp_path):
    owner, public = both
    (tmp_path / "public-url.txt").write_text("https://calm-lake.trycloudflare.com\n")
    meta = owner.get("/api/meta").json()
    assert meta["public_url"] == "https://calm-lake.trycloudflare.com"
    assert meta["extension_dir"] and meta["phone_link"] is False
    friend = public.get("/api/meta").json()
    assert friend["public_url"] is None and friend["extension_dir"] is None
    assert public.post("/api/gamedata/refresh").status_code == 403
    assert public.post("/api/profile/phone-link").status_code == 403


def test_phone_link_opens_the_owners_data_on_the_public_site(both, fake):
    owner, public = both
    fake.enka["700000002"] = (200, SHOWCASE)
    assert owner.post("/api/enka/700000002").status_code == 200
    key = owner.post("/api/profile/phone-link").json()["key"]
    assert owner.get("/api/meta").json()["phone_link"] is True
    mine = public.get("/api/accounts", headers={"X-Profile-Key": key}).json()
    assert [a["uid"] for a in mine] == ["700000002"]

    newer = owner.post("/api/profile/phone-link").json()["key"]  # a new link turns the old off
    assert public.get("/api/accounts", headers={"X-Profile-Key": key}).status_code == 401
    assert public.get("/api/accounts", headers={"X-Profile-Key": newer}).status_code == 200
    assert owner.delete("/api/profile/phone-link").status_code == 204
    assert public.get("/api/accounts", headers={"X-Profile-Key": newer}).status_code == 401
    assert owner.get("/api/accounts").json()  # the owner's own address still works


def test_public_address_is_rate_limited_and_the_owner_is_not(both):
    owner, public = both
    limiter = owner.app.app.state.rate_limiter
    for _ in range(3):
        owner.get("/api/meta")
    assert not any(limiter.hits.values())
    public.get("/api/meta", headers={"CF-Connecting-IP": "198.51.100.9"})
    assert any(limiter.hits.values())


def test_built_site_is_cached_and_compressed(tmp_path, fake):
    build = tmp_path / "build"
    (build / "_app" / "immutable").mkdir(parents=True)
    (build / "index.html").write_text("<!doctype html>" + "x" * 2000)
    (build / "_app" / "immutable" / "app.abc123.js").write_text("console.log(1);" * 200)
    cfg = replace(
        settings,
        db_path=tmp_path / "planner.db",
        frontend_dir=build,
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
        gamedata_dir=tmp_path / "gamedata",
    )
    app = create_app(cfg, http=httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    with TestClient(app) as c:
        asset = c.get("/_app/immutable/app.abc123.js", headers={"Accept-Encoding": "gzip"})
        assert "immutable" in asset.headers["cache-control"]
        assert asset.headers["content-encoding"] == "gzip"
        page = c.get("/u/700000001", headers={"Accept-Encoding": "gzip"})
        assert page.headers["cache-control"] == "no-cache"  # a new version shows up at once


def test_admin_page_is_only_for_the_owner(both, fake, tmp_path):
    owner, public = both
    fake.enka["700000003"] = (200, SHOWCASE)
    key = public.post("/api/profile").json()["key"]
    public.post("/api/enka/700000003", headers={"X-Profile-Key": key})
    public.post(
        "/api/feedback",
        json={"message": "The teams page is slow", "page": "/teams"},
        headers={"X-Profile-Key": key},
    )

    assert public.get("/api/admin").status_code == 403
    assert public.get("/api/admin", headers={"X-Profile-Key": key}).status_code == 403
    assert public.post("/api/admin/backup").status_code == 403

    admin = owner.get("/api/admin").json()
    assert admin["counts"]["people"] == 1 and admin["counts"]["game_accounts"] == 1
    friend = next(p for p in admin["people"] if not p["yours"])
    assert friend["game_accounts"] == 1 and friend["data_from"] == ["enka"]
    assert admin["feedback"][0]["message"] == "The teams page is slow"
    db = admin["database"]
    assert db["engine"].startswith("SQLite") and db["journal"] == "wal"
    assert {"name": "account", "rows": 1} in db["tables"]

    made = owner.post("/api/admin/backup").json()
    assert (tmp_path / "backups" / made["file"]).stat().st_size == made["bytes"] > 0
    assert owner.get("/api/admin").json()["database"]["backups"][0]["file"] == made["file"]


def test_public_address_from_settings_on_a_server(tmp_path, fake):
    cfg = replace(
        settings,
        db_path=tmp_path / "planner.db",
        frontend_dir=tmp_path / "no-frontend",
        auto_sync_hours=0,
        gamedata_refresh_hours=0,
        gamedata_dir=tmp_path / "gamedata",
        public_url="https://paimon.duckdns.org",
    )
    app = create_app(cfg, http=httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    with TestClient(Tagged(app, OWNER)) as owner:
        assert owner.get("/api/meta").json()["public_url"] == "https://paimon.duckdns.org"


def test_listen_binds_several_addresses_and_skips_unusable_ones():
    from app.serve import listen

    socks = listen(["127.0.0.1", "203.0.113.77"], 0)  # the second isn't on this machine
    try:
        assert len(socks) == 1 and socks[0].getsockname()[0] == "127.0.0.1"
    finally:
        for s in socks:
            s.close()
    with pytest.raises(OSError):
        listen(["203.0.113.77"], 0)
