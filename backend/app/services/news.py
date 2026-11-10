"""Characters HoYoverse has officially revealed, from its HoYoLAB news, cached on disk.

The newest official info posts are listed every few hours; a post that might be a reveal is
opened once and remembered either way (posts don't change), so a refresh is usually one or
three list requests. Visitors get the cached list at once while a stale one refreshes in the
background; if HoYoLAB is down the old list stays.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.sources import hoyolab_news as hn
from app.sources.common import SourceError

log = logging.getLogger(__name__)

REFRESH_SECONDS = 6 * 3600
KEEP_DAYS = 120  # reveals older than this are about characters that are long out
NEW_POSTS_PER_REFRESH = 30
POST_DELAY = 0.3  # seconds between post requests


class NewsStore:
    def __init__(
        self,
        http: httpx.AsyncClient,
        path: Path,
        clock: Callable[[], float] = time.time,
        post_delay: float = POST_DELAY,
    ):
        self.http = http
        self.path = path
        self.clock = clock
        self.post_delay = post_delay
        self._data: dict[str, Any] | None = None
        self._lock = asyncio.Lock()
        self._background: set[asyncio.Task] = set()

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {"fetched": 0, "posts": {}}
        return self._data

    def _save(self, data: dict[str, Any]) -> None:
        self._data = data
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Couldn't save the news cache: %s", type(exc).__name__)

    async def reveals(self) -> list[dict[str, Any]]:
        """Revealed characters, newest first: name, title, element, revealed_at, url."""
        data = self._load()
        if not data["fetched"]:
            try:
                await self.refresh()
            except SourceError as exc:
                log.warning("News fetch failed: %s", exc.code)
        elif self.clock() - data["fetched"] > REFRESH_SECONDS:
            self._refresh_later()
        return self._reveals(self._load())

    async def warm(self, delay: float = 60) -> None:
        """Read the news once soon after startup, so the first visitor doesn't wait for it."""
        await asyncio.sleep(delay)
        try:
            await self.reveals()
        except Exception as exc:  # noqa: BLE001  (a visitor's request will try again)
            log.warning("News warm-up failed: %s", type(exc).__name__)

    def _refresh_later(self) -> None:
        if self._lock.locked() or self._background:
            return

        async def run() -> None:
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001  (the old list stays)
                log.warning("News refresh failed: %s", type(exc).__name__)

        task = asyncio.create_task(run())
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def refresh(self) -> None:
        async with self._lock:
            data = self._load()
            posts: dict[str, Any] = dict(data["posts"])
            oldest = self.clock() - KEEP_DAYS * 86400
            listed = await hn.fetch_list(self.http)
            opened = 0
            for item in listed:
                pid = item["post_id"]
                if pid in posts or item["created_at"] < oldest:
                    continue
                if not hn.might_be_reveal(item["subject"]):
                    posts[pid] = None
                    continue
                if opened >= NEW_POSTS_PER_REFRESH:
                    break
                if opened:
                    await asyncio.sleep(self.post_delay)
                opened += 1
                try:
                    content = await hn.fetch_post(self.http, pid)
                except SourceError as exc:  # keep what we have; the rest waits for next time
                    log.warning("News post fetch failed: %s", exc.code)
                    break
                reveal = hn.parse_reveal(content)
                posts[pid] = reveal and {**reveal, "created_at": item["created_at"]}
            # Forget posts too old to matter, so the cache stays small.
            listed_ids = {i["post_id"] for i in listed}
            posts = {
                pid: p
                for pid, p in posts.items()
                if pid in listed_ids or (p and p["created_at"] >= oldest)
            }
            self._save({"fetched": self.clock(), "posts": posts})

    def _reveals(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        oldest = self.clock() - KEEP_DAYS * 86400
        found = sorted(
            ((pid, p) for pid, p in data["posts"].items() if p and p["created_at"] >= oldest),
            key=lambda x: -x[1]["created_at"],
        )
        out, seen = [], set()
        for pid, p in found:
            if p["name"].casefold() in seen:
                continue
            seen.add(p["name"].casefold())
            out.append(
                {
                    "name": p["name"],
                    "title": p["title"],
                    "element": p["element"],
                    "revealed_at": datetime.fromtimestamp(p["created_at"], UTC)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z"),
                    "url": hn.POST_URL.format(post_id=pid),
                }
            )
        return out
