"""What HoYoverse has officially announced on HoYoLAB, cached on disk: characters on their way,
and the banners of the current or next phase.

The newest official info posts are listed every few hours in the background; a post that
might matter is opened once and remembered either way (posts don't change), so a refresh is
usually three list requests. Visitors never wait for it; if HoYoLAB is down the old list
stays.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.gamedata.catalog import BannerSpec
from app.pity.schedule import VERSION_DAYS, next_version_name
from app.sources import hoyolab_news as hn
from app.sources.common import SourceError

log = logging.getLogger(__name__)

REFRESH_SECONDS = 6 * 3600
KEEP_DAYS = 120  # older news is about characters and banners that are long out
NEW_POSTS_PER_REFRESH = 30
POST_DELAY = 0.3  # seconds between post requests
CACHE_FORMAT = 2  # bump when what we keep from a post changes (posts are then read again)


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

    def _load(self) -> dict[str, Any]:
        if self._data is None:
            data: Any = None
            with contextlib.suppress(OSError, ValueError):
                data = json.loads(self.path.read_text(encoding="utf-8"))
            fresh = isinstance(data, dict) and data.get("format") == CACHE_FORMAT
            self._data = data if fresh else {"format": CACHE_FORMAT, "posts": {}}
        return self._data

    def _save(self, posts: dict[str, Any]) -> None:
        self._data = {"format": CACHE_FORMAT, "fetched": self.clock(), "posts": posts}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Couldn't save the news cache: %s", type(exc).__name__)

    async def refresh(self) -> None:
        """Read what's new. Raises SourceError if the list can't be read."""
        async with self._lock:
            posts: dict[str, Any] = dict(self._load()["posts"])
            oldest = self.clock() - KEEP_DAYS * 86400
            listed = await hn.fetch_list(self.http)
            opened = 0
            for item in listed:
                pid = item["post_id"]
                if pid in posts or item["created_at"] < oldest:
                    continue
                topic = hn.topic(item["subject"])
                if topic is None:
                    posts[pid] = None
                    continue
                if opened >= NEW_POSTS_PER_REFRESH:
                    break
                if opened:
                    await asyncio.sleep(self.post_delay)
                opened += 1
                try:
                    text = await hn.fetch_post(self.http, pid)
                except SourceError as exc:  # keep what we have; the rest waits for next time
                    log.warning("News post fetch failed: %s", exc.code)
                    break
                posts[pid] = _facts(topic, item, text)
            # Forget posts too old to matter, so the cache stays small.
            listed_ids = {i["post_id"] for i in listed}
            posts = {
                pid: p
                for pid, p in posts.items()
                if pid in listed_ids or (p and p["created_at"] >= oldest)
            }
            self._save(posts)

    def _recent(self, *kinds: str) -> list[tuple[str, dict[str, Any]]]:
        """Kept posts of these kinds, newest first."""
        oldest = self.clock() - KEEP_DAYS * 86400
        found = [
            (pid, p)
            for pid, p in self._load()["posts"].items()
            if p and p["kind"] in kinds and p["created_at"] >= oldest
        ]
        return sorted(found, key=lambda x: -x[1]["created_at"])

    def reveals(self) -> list[dict[str, Any]]:
        """Characters on their way, newest news first: name, title, element, rarity, banner,
        opens (a date), phase (the last four None until HoYoverse says), revealed_at, url."""
        people: dict[str, dict[str, Any]] = {}
        for pid, p in self._recent("reveal", "showcase"):
            row = people.setdefault(
                p["name"].casefold(),
                {
                    **dict.fromkeys(("title", "element", "rarity", "banner", "opens", "phase")),
                    "name": p["name"],
                    "revealed_at": _iso(p["created_at"]),
                    "url": hn.POST_URL.format(post_id=pid),
                },
            )
            for key in row:
                if row[key] is None:
                    row[key] = p.get(key)
        return list(people.values())

    def notices(self) -> list[dict[str, Any]]:
        """Event Wishes Notices, newest first: {version, phase, banners}."""
        return [
            {key: p[key] for key in ("version", "phase", "banners")}
            for _, p in self._recent("wishes")
        ]


def _facts(topic: hn.Topic, item: dict[str, Any], text: list[str]) -> dict[str, Any] | None:
    """All we keep of a post (None: nothing)."""
    found: dict[str, Any] | None
    if topic == "wishes":
        banners = hn.parse_wishes(text)
        version, phase = hn.notice_of(item["subject"])
        found = {"version": version, "phase": phase, "banners": banners} if banners else None
        if not banners:
            log.warning("Couldn't read the wish notice %s", item["post_id"])
    elif topic == "showcase":
        posted = datetime.fromtimestamp(item["created_at"], UTC)
        found = hn.parse_showcase(item["subject"], text, posted)
    else:
        found = hn.parse_reveal(text)
    return found and {"kind": topic, "created_at": item["created_at"], **found}


def _iso(seconds: float) -> str:
    when = datetime.fromtimestamp(seconds, UTC)
    return when.isoformat(timespec="seconds").replace("+00:00", "Z")


def _naive(t: datetime) -> datetime:
    return t.replace(tzinfo=None)


def official_banners(
    known: Iterable[BannerSpec], notices: list[dict[str, Any]]
) -> list[BannerSpec]:
    """Announced banners the game data doesn't have yet. They get the ids the game data will
    use, so a charted weapon stays set once it catches up."""
    known = list(known)
    # Version → its update, a worldwide instant; versions run 42 days, so the next ones are
    # known ahead of the game data.
    updates = {
        b.version: b.start
        for b in known
        if b.phase == 1 and b.gacha_type == "301" and b.start.tzinfo is not None
    }
    if not updates:
        return []
    last = max(updates.values())
    version = next(v for v, start in updates.items() if start == last)
    for _ in range(2):
        version, last = next_version_name(version), last + timedelta(days=VERSION_DAYS)
        updates[version] = last

    out: list[BannerSpec] = []
    for notice in notices:
        for b in notice["banners"]:
            end = datetime.fromisoformat(b["end"])
            begins = datetime.fromisoformat(b["start"]) if b["start"] else None
            # The version it's in: the last update before it was well under way.
            inside = begins + timedelta(days=1) if begins else end - timedelta(days=7)
            before = [(v, t) for v, t in updates.items() if _naive(t) <= inside]
            if not before:
                continue
            version, update = max(before, key=lambda v: v[1])
            if inside - _naive(update) > timedelta(days=VERSION_DAYS):
                continue
            phase = notice["phase"] or (
                2 if begins and begins - _naive(update) > timedelta(days=7) else 1
            )
            version = notice["version"] or version
            spec = BannerSpec(
                id=f"{version}-{phase}-{b['gacha_type']}",
                gacha_type=b["gacha_type"],
                version=version,
                phase=phase,
                start=begins or update,
                end=end,
                featured5=tuple(b["featured5"]),
                featured4=tuple(b["featured4"]),
                name=b["name"],
            )
            if not any(_same_slot(spec, k) for k in [*known, *out]):
                out.append(spec)
    return out


def _same_slot(a: BannerSpec, b: BannerSpec) -> bool:
    """The same banner, or two of one kind open at once (only one can be)."""
    if a.id == b.id:
        return True
    shared = min(_naive(a.end), _naive(b.end)) - max(_naive(a.start), _naive(b.start))
    return a.gacha_type == b.gacha_type and shared > timedelta(days=1)
