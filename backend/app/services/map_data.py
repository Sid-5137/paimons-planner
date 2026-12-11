"""The Map page's data: HoYoLAB's spots, cached on disk and refreshed daily.

A map's snapshot (categories, compact spots, floor names) is fetched on first use and then
served from memory. Once it's a day old the next visitor still gets it at once, while a fresh
copy is fetched in the background; if HoYoLAB is down, the old copy stays. Only the category
groups in data/map.yaml are fetched (about 16,000 spots on Teyvat).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.sources import hoyolab_map as hm
from app.sources.common import SourceError

log = logging.getLogger(__name__)

REFRESH_SECONDS = 24 * 3600
STRIDE = 5  # a spot in the page's flat lists: id, x, y, floor, area
CACHE_FORMAT = 2  # bump when STRIDE or the snapshot's shape changes (old caches are refetched)
NOTES_KEPT = 2000  # spot notes kept in memory (fetched when someone opens a spot)
NOTE_SECONDS = 24 * 3600


@dataclass(frozen=True)
class MapConfig:
    groups: tuple[int, ...]
    layers: tuple[dict[str, Any], ...]
    explored_map: int = 0
    # Area id → the Battle Chronicle regions in it (see map.yaml → explored).
    explored_areas: dict[int, tuple[str, ...]] = field(default_factory=dict)

    def labels_where(self, done_when: str) -> set[int]:
        return {
            label["id"]
            for layer in self.layers
            if layer.get("done_when") == done_when
            for label in layer["labels"]
        }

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
                "done_when": layer.get("done_when"),
                "labels": [{**lab, "id": int(lab["id"])} for lab in labels],
            }
        )
    explored = raw.get("explored") or {}
    return MapConfig(
        groups=tuple(int(g) for g in raw.get("groups") or []),
        layers=tuple(layers),
        explored_map=int(explored.get("map") or 0),
        explored_areas={
            int(area): tuple(str(n) for n in names)
            for area, names in (explored.get("areas") or {}).items()
        },
    )


def _name(text: str) -> str:
    return " ".join(str(text).split()).casefold()


def explored_areas(regions: list[dict[str, Any]], areas: dict[int, tuple[str, ...]]) -> list[int]:
    """Areas whose listed Battle Chronicle regions, and their sub-regions, are all 100%
    explored. A listed region missing from the chronicle means "not explored": a renamed or
    new region can only hide too little, never too much."""
    by_name = {_name(r["name"]): r for r in regions}
    done = []
    for area, names in areas.items():
        found = [by_name.get(_name(n)) for n in names]
        if not names or not all(found):
            continue
        ids = {r["id"] for r in found}
        group = [*found, *(r for r in regions if r.get("parent") in ids)]
        if all(float(r.get("explored") or 0) >= 100 for r in group):
            done.append(area)
    return sorted(done)


def all_found(
    stats: dict[str, int], stat_by_label: dict[int, str], totals: dict[int, int], labels: set[int]
) -> list[int]:
    """Kinds (oculi) where the Battle Chronicle's count equals every spot on HoYoLAB's maps.
    Exactly equal: a count above the maps' total means the maps miss some, so it proves
    nothing."""
    out = []
    for label in labels:
        key = stat_by_label.get(label)
        if key in stats and totals.get(label) and stats[key] == totals[label]:
            out.append(label)
    return sorted(out)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def compact(
    labels: list[dict[str, Any]], points: list[dict[str, Any]], floors: dict[int, str]
) -> dict[str, Any]:
    """What the page gets: categories with spots, and spots as flat [id, x, y, floor, area,
    …] lists per category (about a quarter of the size of one object per spot)."""
    by_label: dict[int, list[int]] = {}
    for p in sorted(points, key=lambda p: p["id"]):
        by_label.setdefault(p["label"], []).extend((p["id"], p["x"], p["y"], p["floor"], p["area"]))
    used_floors = {p["floor"] for p in points if p["floor"]}
    shown = []
    for lab in labels:
        count = len(by_label.get(lab["id"], ())) // STRIDE
        if count or lab["parent"] == 0:
            shown.append({**lab, "count": count})
    groups_used = {lab["parent"] for lab in shown if lab["count"]}
    shown = [lab for lab in shown if lab["count"] or lab["id"] in groups_used]
    return {
        "format": CACHE_FORMAT,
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
        self._encoded: dict[int, tuple[str, bytes, str]] = {}  # map → (its time, JSON, ETag)
        self._spot_ids: dict[int, tuple[str, set[int]]] = {}  # map → (snapshot time, ids)

    # --- cached files ---------------------------------------------------------------------

    def _path(self, key: str) -> Path:
        return self.folder / f"{key}.json"

    def _read(self, key: str) -> dict[str, Any] | None:
        if key not in self._data:
            try:
                data = json.loads(self._path(key).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            if key.startswith("map-") and data.get("format") != CACHE_FORMAT:
                return None  # saved by an older version of the app
            self._data[key] = data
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
            "stride": STRIDE,  # browsers may still hold an older copy (4 numbers a spot)
            **{k: v for k, v in data.items() if k not in ("fetched", "format")},
        }

    async def encoded(self, map_id: int) -> tuple[bytes, str]:
        """`snapshot` as JSON, and its ETag: the same 450 KB for everyone, worked out once."""
        snapshot = await self.snapshot(map_id)
        kept = self._encoded.get(map_id)
        if kept is None or kept[0] != snapshot["updated"]:
            body = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode()
            tag = f'W/"{hashlib.sha256(body).hexdigest()[:20]}"'
            kept = self._encoded[map_id] = (snapshot["updated"], body, tag)
        return kept[1], kept[2]

    async def totals(self) -> dict[int, int]:
        """Spots per category across every published map (for "all found")."""
        out: dict[int, int] = {}
        for m in await self.maps():
            try:
                snapshot = await self.snapshot(m["id"])
            except SourceError:
                continue
            for lab in snapshot["labels"]:
                out[lab["id"]] = out.get(lab["id"], 0) + lab["count"]
        return out

    async def has_spot(self, map_id: int, point_id: int) -> bool:
        snapshot = await self.snapshot(map_id)
        cached = self._spot_ids.get(map_id)
        if cached is None or cached[0] != snapshot["updated"]:
            ids = {pid for flat in snapshot["points"].values() for pid in flat[::STRIDE]}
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
