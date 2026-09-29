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
    )


settings = load_settings()
