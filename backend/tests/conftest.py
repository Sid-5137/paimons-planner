"""Shared fixtures: a fake HoYoverse wish API and an app client on a temporary database."""

from dataclasses import replace
from datetime import datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from fake_hoyo import FakeHoyo, make_records
from fastapi.testclient import TestClient

from app.main import create_app
from app.secret_box import SecretBox
from app.settings import settings


@pytest.fixture(autouse=True)
def owner_host(monkeypatch):
    """The test client calls itself "testserver", which the owner's address would refuse."""
    from app import hosting

    monkeypatch.setattr(hosting, "OWNER_HOSTS", hosting.OWNER_HOSTS | {"testserver"})


@pytest.fixture
def fake():
    start = datetime(2026, 9, 1)
    return FakeHoyo(
        {
            "301": make_records(
                "301", 45, 1_800_000_000_000_000_000, start, {40: "Diluc"}, {10: "Bennett"}
            ),
            "400": make_records("400", 10, 1_800_000_000_000_001_000, start, {}),
            "302": make_records(
                "302", 25, 1_800_000_000_000_002_000, start, {20: "Whitelake Frostfeather"}
            ),
        }
    )


@pytest.fixture
def client(tmp_path, fake):
    cfg = replace(
        settings,
        db_path=tmp_path / "test.db",
        frontend_dir=tmp_path / "no-frontend",
        hoyo_min_interval=0,
        auto_sync_hours=0,
        gamedata_refresh_hours=0,  # never fetch game data in tests
        gamedata_dir=tmp_path / "gamedata",
        mode="local",
    )
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    box = SecretBox(Fernet.generate_key())  # never touch the real OS credential store
    with TestClient(create_app(cfg, http=http, secret_box=box)) as c:
        yield c
