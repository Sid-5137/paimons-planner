"""Housekeeping while the app runs: accounts whose 7-day "delete my account" wait is over
are deleted for good, and old email-code records go."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from sqlmodel import Session

from app.services.login_guard import prune_login_guards
from app.storage import repository as repo
from app.storage.db import get_engine

log = logging.getLogger(__name__)


def purge_due_profiles(now: datetime | None = None) -> int:
    """Delete every profile whose deletion time has passed. Returns how many went."""
    now = now or datetime.now(UTC)
    with Session(get_engine()) as s:
        due = repo.profiles_due_for_deletion(s, now)
        for profile_id in due:
            repo.delete_profile(s, profile_id)
    if due:
        log.info("Deleted %d account(s) whose 7 days were up", len(due))
    return len(due)


async def cleanup_loop(every_seconds: float = 3600) -> None:
    await asyncio.sleep(30)  # let startup settle
    while True:
        try:
            purge_due_profiles()
            prune_login_guards()
        except Exception as exc:  # noqa: BLE001  (never let the loop die)
            log.warning("Account clean-up failed: %s", type(exc).__name__)
        await asyncio.sleep(every_seconds)
