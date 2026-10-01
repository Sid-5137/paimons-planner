"""The Map page's data: HoYoLAB's spots, cached on disk and refreshed daily.

A map's snapshot (categories, compact spots, floor names) is fetched on first use and then
served from memory. Once it's a day old the next visitor still gets it at once, while a fresh
copy is fetched in the background; if HoYoLAB is down, the old copy stays. Only the category
groups in data/map.yaml are fetched (about 16,000 spots on Teyvat).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.sources import hoyolab_map as hm
from app.sources.common import SourceError

log = logging.getLogger(__name__)

REFRESH_SECONDS = 24 * 3600
NOTES_KEPT = 2000  # spot notes kept in memory (fetched when someone opens a spot)
NOTE_SECONDS = 24 * 3600


@dataclass(frozen=True)
class MapConfig:
    groups: tuple[int, ...]
    layers: tuple[dict[str, Any], ...]

    def stats(self) -> dict[int, str]:
        """Category id → its Battle Chronicle counter."""
        return {
            label["id"]: label["stat"]
            for layer in self.layers
            for label in layer["labels"]
            if label.get("stat")
        }


def load_config(data_dir: Path) -> MapConfig:
    raw = yaml.load((data_dir / "map.yaml").read_text(encoding="utf-8"), Loader=yaml.CSafeLoader)
    layers = []
    for layer in raw.get("layers") or []:
        # A label is `{id: 17, stat: …}`, or just its id.
        labels = [
            lab if isinstance(lab, dict) else {"id": lab} for lab in layer.get("labels") or []
        ]
        layers.append(
            {
                "key": str(layer["key"]),
                "name": str(layer["name"]),
                "done": str(layer.get("done", "Done")),
                "title": str(layer.get("title", "{name}")),
                "show": bool(layer.get("show", False)),
                "labels": [{**lab, "id": int(lab["id"])} for lab in labels],
            }
        )
    return MapConfig(tuple(int(g) for g in raw.get("groups") or []), tuple(layers))


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def compact(
    labels: list[dict[str, Any]], points: list[dict[str, Any]], floors: dict[int, str]
) -> dict[str, Any]:
    """What the page gets: categories with spots, and spots as flat [id, x, y, floor, …]
    lists per category (about a quarter of the size of one object per spot)."""
    by_label: dict[int, list[int]] = {}
    for p in sorted(points, key=lambda p: p["id"]):
        by_label.setdefault(p["label"], []).extend((p["id"], p["x"], p["y"], p["floor"]))
    used_floors = {p["floor"] for p in points if p["floor"]}
    shown = []
    for lab in labels:
        count = len(by_label.get(lab["id"], ())) // 4
        if count or lab["parent"] == 0:
            shown.append({**lab, "count": count})
    groups_used = {lab["parent"] for lab in shown if lab["count"]}
    shown = [lab for lab in shown if lab["count"] or lab["id"] in groups_used]
    return {
        "labels": shown,
        "points": {str(k): v for k, v in by_label.items()},
        "floors": {str(k): v for k, v in floors.items() if k in used_floors},
    }


class MapStore:
    def __init__(
        self,
        http: httpx.AsyncClient,
        folder: Path,
        config: MapConfig,
        clock: Callable[[], float] = time.time,
    ):
        self.http = http
        self.folder = folder
        self.config = config
        self.clock = clock
        self._data: dict[str, dict[str, Any]] = {}  # "maps" | "map-2" → {"fetched", ...}
        self._locks: dict[str, asyncio.Lock] = {}
        self._background: set[asyncio.Task] = set()
        self._notes: OrderedDict[tuple[int, int], tuple[float, dict[str, str]]] = OrderedDict()
        self._spot_ids: dict[int, tuple[str, set[int]]] = {}  # map → (snapshot time, ids)

    # --- cached files ---------------------------------------------------------------------

    def _path(self, key: str) -> Path:
        return self.folder / f"{key}.json"

    def _read(self, key: str) -> dict[str, Any] | None:
        if key not in self._data:
            try:
                self._data[key] = json.loads(self._path(key).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
        return self._data[key]

    def _write(self, key: str, value: dict[str, Any]) -> None:
        self._data[key] = value
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            tmp = self._path(key).with_suffix(".tmp")
            tmp.write_text(json.dumps(value, separators=(",", ":")), encoding="utf-8")
            tmp.replace(self._path(key))
        except OSError as exc:  # memory still has it; the disk copy is only for restarts
            log.warning("Couldn't save the map cache: %s", type(exc).__name__)

    async def _cached(self, key: str, fetch: Callable[[], Any]) -> dict[str, Any]:
        """Fresh data, or stale data now plus a background refresh, or a first fetch."""
        current = self._read(key)
        if current is not None:
            if self.clock() - current["fetched"] > REFRESH_SECONDS:
                self._refresh_later(key, fetch)
            return current
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            current = self._read(key)
            if current is None:
                current = {"fetched": self.clock(), **await fetch()}
                self._write(key, current)
            return current

    def _refresh_later(self, key: str, fetch: Callable[[], Any]) -> None:
        lock = self._locks.setdefault(key, asyncio.Lock())
        if lock.locked():
            return

        async def run() -> None:
            async with lock:
                try:
                    self._write(key, {"fetched": self.clock(), **await fetch()})
                except Exception as exc:  # noqa: BLE001  (keep the old copy)
                    log.warning("Map refresh (%s) failed: %s", key, type(exc).__name__)

        task = asyncio.create_task(run())
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    # --- what the API serves -------------------------------------------------------------

    async def maps(self) -> list[dict[str, Any]]:
        async def fetch() -> dict[str, Any]:
            maps = await hm.fetch_maps(self.http)
            if not maps:
                raise SourceError("map_error", "The HoYoLAB map didn't list any maps.")
            return {"maps": maps}

        return (await self._cached("maps", fetch))["maps"]

    async def snapshot(self, map_id: int) -> dict[str, Any]:
        async def fetch() -> dict[str, Any]:
            labels = await hm.fetch_labels(self.http, map_id)
            points: list[dict[str, Any]] = []
            for group in self.config.groups:
                points += await hm.fetch_points(self.http, map_id, group)
            try:
                floors = await hm.fetch_floors(self.http, map_id)
            except SourceError:
                floors = {}  # floor names are a nicety
            return compact(labels, points, floors)

        data = await self._cached(f"map-{map_id}", fetch)
        return {
            "id": map_id,
            "updated": _iso(data["fetched"]),
            **{k: v for k, v in data.items() if k != "fetched"},
        }

    async def has_spot(self, map_id: int, point_id: int) -> bool:
        snapshot = await self.snapshot(map_id)
        cached = self._spot_ids.get(map_id)
        if cached is None or cached[0] != snapshot["updated"]:
            ids = {pid for flat in snapshot["points"].values() for pid in flat[::4]}
            cached = self._spot_ids[map_id] = (snapshot["updated"], ids)
        return point_id in cached[1]

    async def note(self, map_id: int, point_id: int) -> dict[str, str]:
        """A spot's note; only spots the page shows, so visitors can't make us fetch others."""
        key = (map_id, point_id)
        hit = self._notes.get(key)
        if hit and self.clock() - hit[0] < NOTE_SECONDS:
            self._notes.move_to_end(key)
            return hit[1]
        if not await self.has_spot(map_id, point_id):
            raise KeyError(point_id)
        note = await hm.fetch_point_note(self.http, map_id, point_id)
        self._notes[key] = (self.clock(), note)
        while len(self._notes) > NOTES_KEPT:
            self._notes.popitem(last=False)
        return note
