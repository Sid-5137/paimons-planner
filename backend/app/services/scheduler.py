"""Background auto-sync: keeps linked accounts fresh while the app runs."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from sqlmodel import Session

from app.services.linking import run_link_sync
from app.storage import repository as repo
from app.storage.db import get_engine

log = logging.getLogger(__name__)


def _aware(t: datetime | None) -> datetime | None:
    if t is None:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


async def auto_sync_loop(app: FastAPI, every_hours: float, check_seconds: float = 300) -> None:
    """Sync each linked account when its last sync is older than `every_hours`."""
    await asyncio.sleep(15)  # let startup settle
    while True:
        try:
            await sync_due_links(app, every_hours)
        except Exception as exc:  # noqa: BLE001  (never let the loop die)
            log.warning("Auto-sync check failed: %s", type(exc).__name__)
        await asyncio.sleep(check_seconds)


async def sync_due_links(app: FastAPI, every_hours: float) -> int:
    box = app.state.secret_box
    if box is None:
        return 0
    engine = get_engine()
    cutoff = datetime.now(UTC) - timedelta(hours=every_hours)
    with Session(engine) as s:
        leaving = repo.profiles_pending_deletion(s)  # "delete my account": stop syncing
        due = [
            (link.id, link.profile_id)
            for link in repo.all_links(s)
            if link.id not in app.state.syncing
            and link.profile_id not in leaving
            and (link.last_sync_at is None or _aware(link.last_sync_at) < cutoff)
        ]
    for link_id, profile_id in due:
        with Session(engine) as s:
            run = repo.create_import_run(s, profile_id, "auto")
        log.info("Auto-syncing link %s", link_id)
        await run_link_sync(
            engine, app.state.gacha_client, box, run.id, profile_id, link_id, app.state.syncing
        )
    return len(due)
