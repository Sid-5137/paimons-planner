"""Runtime settings from environment variables (prefix PP_)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


@dataclass(frozen=True)
class Settings:
    # "local": one implicit profile, no keys. "hosted": profiles identified by a private key.
    mode: str
    db_path: Path
    data_dir: Path
    frontend_dir: Path
    cors_origins: tuple[str, ...]
    # Minimum seconds between two requests to HoYoverse, shared by every import in the process.
    hoyo_min_interval: float
    # Re-sync linked accounts this often while the app runs (0 turns auto-sync off).
    auto_sync_hours: float
    # Where the app writes its own refreshed game data, and how often it checks (0 = never).
    gamedata_dir: Path = BACKEND_DIR / "var" / "gamedata"
    gamedata_refresh_hours: float = 24
    # Behind a tunnel or proxy every request arrives from the proxy; this header carries the
    # visitor's address ("cf-connecting-ip" for Cloudflare, "fly-client-ip" on Fly.io). Set
    # it only when the app can't be reached except through that proxy.
    client_ip_header: str = ""
    max_body_mb: float = 10  # largest request body (uploads) accepted
    # The public address on a server (https://…); on the PC host.cmd writes it to a file.
    public_url: str = ""


def load_settings() -> Settings:
    env = os.environ.get
    return Settings(
        mode=env("PP_MODE", "local"),
        db_path=Path(env("PP_DB_PATH", str(BACKEND_DIR / "var" / "planner.db"))),
        data_dir=Path(env("PP_DATA_DIR", str(REPO_DIR / "data"))),
        frontend_dir=Path(env("PP_FRONTEND_DIR", str(REPO_DIR / "frontend" / "build"))),
        cors_origins=tuple(
            o.strip()
            for o in env("PP_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(
                ","
            )
            if o.strip()
        ),
        hoyo_min_interval=float(env("PP_HOYO_MIN_INTERVAL", "0.35")),
        auto_sync_hours=float(env("PP_AUTO_SYNC_HOURS", "6")),
        gamedata_dir=Path(env("PP_GAMEDATA_DIR", str(BACKEND_DIR / "var" / "gamedata"))),
        gamedata_refresh_hours=float(env("PP_GAMEDATA_REFRESH_HOURS", "24")),
        client_ip_header=env("PP_CLIENT_IP_HEADER", "").strip().lower(),
        max_body_mb=float(env("PP_MAX_BODY_MB", "10")),
        public_url=env("PP_PUBLIC_URL", "").strip().rstrip("/"),
    )


settings = load_settings()


def request_mode(scope, cfg: Settings) -> str:
    """The mode for one request: the one its address was given (see app.serve), else cfg's."""
    return scope.get("pp_mode") or cfg.mode
