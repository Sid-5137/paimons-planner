"""HoYoLAB Interactive Map: HoYoverse's own map of Teyvat, read-only and without a login.

https://act.hoyolab.com/ys/app/interactive-map/ loads public JSON from the API below; we read
the same: the published maps and their tile layout, the category ("label") tree, the spots
in a category group, underground floors, and one spot's note and screenshot. Map pictures
(256 px WebP tiles) and category icons stay on HoYoverse's CDN, and browsers load them from
there.

Coordinates: a spot's (x, y) plus the map's `origin` is its pixel on the full-size map
(zoom 0). Tiles are named {x}_{y}_P0 at zoom 0 and {x}_{y}_N1…N3 when zoomed out.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.sources.common import SourceError

API = "https://sg-public-api-static.hoyolab.com/common/map_user/ys_obc"
TILES = "https://act-webstatic.hoyoverse.com/map_manage/map/{map_id}/{version}/"
PARAMS = {"app_sn": "ys_obc", "lang": "en-us"}
TEYVAT = 2

_VERSION = re.compile(r"^[0-9a-f]{8,64}$")
_CDN = re.compile(r"^https://[a-z0-9.-]+\.(hoyoverse|hoyolab|mihoyo)\.com/[^\s\"'<>]+$")


async def _get(http: httpx.AsyncClient, path: str, **params: Any) -> dict[str, Any]:
    try:
        resp = await http.get(f"{API}/{path}", params={**params, **PARAMS}, timeout=30.0)
        body = resp.json()
    except (httpx.HTTPError, ValueError):
        raise SourceError(
            "network", "Couldn't reach the HoYoLAB map right now. Try again later."
        ) from None
    if resp.status_code != 200 or not isinstance(body, dict) or body.get("retcode") != 0:
        code = body.get("retcode") if isinstance(body, dict) else resp.status_code
        raise SourceError("map_error", f"The HoYoLAB map returned an error ({code}).")
    return body.get("data") or {}


def clean(name: str) -> str:
    """HoYoLAB names carry non-breaking and doubled spaces."""
    return " ".join(str(name or "").split())


def cdn_url(url: str) -> str:
    """Only HoYoverse's own image links get through (they go straight into the page)."""
    url = str(url or "")
    return url if _CDN.match(url) else ""


async def fetch_maps(http: httpx.AsyncClient) -> list[dict[str, Any]]:
    """The published maps (Teyvat first, then places like Enkanomiya) with tile layouts."""
    listed = await _get(http, "v1/map/list", map_id=TEYVAT)
    out = []
    for item in listed.get("list") or []:
        info = (await _get(http, "v3/map/info", map_id=item["id"])).get("info") or {}
        d = info.get("detail_v2") or {}
        size, origin = d.get("total_size") or [], d.get("origin") or []
        if not _VERSION.match(str(d.get("map_version", ""))) or len(size) != 2 or len(origin) != 2:
            continue
        map_id = int(info["id"])
        name = clean(info.get("name", "")).removesuffix(" Interactive Map")
        out.append(
            {
                "id": map_id,
                "name": name or f"Map {map_id}",
                "tiles": TILES.format(map_id=map_id, version=d["map_version"]),
                "size": [int(v) for v in size],
                "origin": [int(v) for v in origin],
                "padding": [int(v) for v in (d.get("padding") or [0, 0])[:2]],
                "content": [int(v) for v in (d.get("original_map_size") or size)[:2]],
                "min_zoom": int(d.get("min_zoom", 0)),
                "max_zoom": int(d.get("max_zoom", 0)),
            }
        )
    return out


async def fetch_labels(http: httpx.AsyncClient, map_id: int) -> list[dict[str, Any]]:
    """Categories as a flat list: {id, name, icon, parent} (parent 0 = a top-level group)."""
    tree = (await _get(http, "v2/map/label/tree", map_id=map_id)).get("tree") or []
    out = []
    for top in tree:
        out.append({"id": int(top["id"]), "name": clean(top["name"]), "icon": "", "parent": 0})
        for child in top.get("children") or []:
            out.append(
                {
                    "id": int(child["id"]),
                    "name": clean(child["name"]),
                    "icon": cdn_url(child.get("icon")),
                    "parent": int(top["id"]),
                }
            )
    return out


async def fetch_points(http: httpx.AsyncClient, map_id: int, group: int) -> list[dict[str, Any]]:
    """Every spot in one top-level category group (HoYoLAB filters by group, not category)."""
    data = await _get(http, "v3/map/point/list", map_id=map_id, label_ids=group)
    out = []
    for p in data.get("point_list") or []:
        if p.get("display_state", 1) != 1:
            continue
        floor = (p.get("point_group") or {}).get("floor_id") or 0
        out.append(
            {
                "id": int(p["id"]),
                "label": int(p["label_id"]),
                "x": round(float(p["x_pos"])),
                "y": round(float(p["y_pos"])),
                "floor": int(floor),
                "area": int(p.get("area_id") or 0),  # on Teyvat: the nation (see map.yaml)
            }
        )
    return out


async def fetch_floors(http: httpx.AsyncClient, map_id: int) -> dict[int, str]:
    """Underground and indoor floors: floor id → its name (e.g. "Hanging Corridor")."""
    data = await _get(http, "v2/map/point_group", map_id=map_id)
    out = {}
    for group in data.get("list") or []:
        for floor in group.get("floors") or []:
            out[int(floor["id"])] = clean(floor.get("floor_name", ""))
    return out


async def fetch_point_note(http: httpx.AsyncClient, map_id: int, point_id: int) -> dict[str, str]:
    """A spot's note ("Northwest of Ridge Watch domain") and screenshot, if it has them."""
    info = (await _get(http, "v1/map/point/info", map_id=map_id, point_id=point_id)).get(
        "info"
    ) or {}
    return {"note": str(info.get("content") or "").strip(), "image": cdn_url(info.get("img"))}
