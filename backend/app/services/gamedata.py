"""Daily game-data refresh, so new banners, Abyss and Theater periods and characters show up
without anyone running the update script.

Once a day the app fetches Snap's Meta.json (one small request: file → content hash). Only
if a file we use changed does it regenerate, into a temporary folder that replaces
backend/var/gamedata/ after a complete, sane run. The repo's data/ is never touched; the
catalog loads whichever copy is newer (see Catalog.load).
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI

from app.gamedata import generate as gen
from app.gamedata.catalog import Catalog, generated_dir
from app.settings import Settings

log = logging.getLogger(__name__)

FIRST_CHECK_SECONDS = 120  # let startup (and the first auto-sync) settle first
MIN_ITEMS_KEPT = 0.9  # a refresh that loses more than 10% of items is rejected


def _meta_of(folder: Path) -> dict[str, str]:
    path = folder / gen.META_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def refresh_blocking(
    data_dir: Path,
    out_dir: Path,
    force: bool = False,
    client_factory: Callable[[], httpx.Client] | None = None,
) -> dict[str, Any]:
    """Check upstream and regenerate if needed. Runs in a worker thread (blocking HTTP)."""
    factory = client_factory or (
        lambda: httpx.Client(headers=gen.HEADERS, follow_redirects=True, timeout=30)
    )
    with factory() as client:
        latest = gen.upstream_meta(client)
        active = generated_dir(data_dir, out_dir)
        if (
            not force
            and latest
            and _meta_of(active) == {"_generator": gen.GENERATOR_VERSION, **latest}
        ):
            return {"status": "current"}
        new = out_dir.with_name(out_dir.name + ".new")
        shutil.rmtree(new, ignore_errors=True)
        summary = gen.generate(client, new, data_dir)

    before = Catalog.load(data_dir, out_dir)
    after = Catalog.load(data_dir, new)
    if len(after.items) < MIN_ITEMS_KEPT * len(before.items) or len(after.banners) < len(
        before.banners
    ):
        shutil.rmtree(new, ignore_errors=True)
        log.warning(
            "Game-data refresh rejected: %d items (had %d), %d banners (had %d)",
            len(after.items),
            len(before.items),
            len(after.banners),
            len(before.banners),
        )
        return {"status": "rejected"}
    old = out_dir.with_name(out_dir.name + ".old")
    shutil.rmtree(old, ignore_errors=True)
    if out_dir.exists():
        out_dir.rename(old)
    new.rename(out_dir)
    shutil.rmtree(old, ignore_errors=True)
    return {"status": "updated", **{k: v for k, v in summary.items() if k != "problems"}}


def reload_catalog(app: FastAPI, cfg: Settings) -> None:
    app.state.catalog = Catalog.load(cfg.data_dir, cfg.gamedata_dir)
    for name in ("teams_cache", "endgame_cache", "artifacts_cache"):
        cache = getattr(app.state, name, None)
        if cache is not None:
            cache.clear()


async def refresh(app: FastAPI, cfg: Settings, force: bool = False) -> dict[str, Any]:
    lock: asyncio.Lock = app.state.__dict__.setdefault("gamedata_lock", asyncio.Lock())
    if lock.locked():
        return {"status": "busy"}
    async with lock:
        result = await asyncio.to_thread(refresh_blocking, cfg.data_dir, cfg.gamedata_dir, force)
        if result["status"] == "updated":
            reload_catalog(app, cfg)
            log.info("Game data refreshed: %s", result)
        return result


async def gamedata_refresh_loop(app: FastAPI, cfg: Settings) -> None:
    await asyncio.sleep(FIRST_CHECK_SECONDS)
    while True:
        try:
            await refresh(app, cfg)
        except Exception as exc:  # noqa: BLE001  (never let the loop die)
            log.warning("Game-data refresh failed: %s", type(exc).__name__)
        await asyncio.sleep(cfg.gamedata_refresh_hours * 3600)
