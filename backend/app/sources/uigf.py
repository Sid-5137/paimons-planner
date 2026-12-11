"""UIGF (Uniformed Interchangeable GachaLog Format) import and export.

Reads v4.x (multi-account, `hk4e` block) and the older single-account v2.x/v3.0 layout.
Writes v4.2. Spec: https://uigf.org/en/standards/uigf.html
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from app.gamedata.catalog import Catalog
from app.gamedata.regions import region_for_uid, utc_offset

from .common import TIME_FORMAT, ImportedWish, SourceError, parse_time

MAX_BYTES = 30 * 1024 * 1024
EXPORT_VERSION = "v4.2"
VALID_TYPES = {"100", "200", "301", "302", "400", "500"}


@dataclass(frozen=True)
class UigfAccount:
    uid: str
    timezone: int | None
    wishes: list[ImportedWish]
    skipped: int


def parse_uigf(raw: bytes, catalog: Catalog) -> list[UigfAccount]:
    if len(raw) > MAX_BYTES:
        raise SourceError("bad_file", "That file is too large to be a wish-history export.")
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError("bad_file", "That file isn't valid JSON.") from exc
    if not isinstance(doc, dict) or not isinstance(doc.get("info"), dict):
        raise SourceError("bad_file", "That file isn't a UIGF wish-history export.")

    info = doc["info"]
    if str(info.get("version", "")).startswith("v4"):
        blocks = doc.get("hk4e") or []
        if not blocks:
            raise SourceError("bad_file", "This UIGF file has no Genshin Impact wishes.")
        return [
            _account(str(b.get("uid", "")), b.get("timezone"), b.get("list") or [], catalog)
            for b in blocks
            if isinstance(b, dict)
        ]
    if info.get("uigf_version"):
        return [
            _account(
                str(info.get("uid", "")),
                info.get("region_time_zone"),
                doc.get("list") or [],
                catalog,
            )
        ]
    raise SourceError("bad_file", "Unknown UIGF version.")


def _account(uid: str, timezone, records: list, catalog: Catalog) -> UigfAccount:
    if not uid.isdigit():
        raise SourceError("bad_file", "The file has an account without a valid UID.")
    wishes: list[ImportedWish] = []
    skipped = 0
    for r in records:
        wish = _record(uid, r, catalog) if isinstance(r, dict) else None
        if wish is None:
            skipped += 1
        else:
            wishes.append(wish)
    tz = int(timezone) if timezone is not None and str(timezone).lstrip("-").isdigit() else None
    return UigfAccount(uid=uid, timezone=tz, wishes=wishes, skipped=skipped)


def _record(uid: str, r: dict, catalog: Catalog) -> ImportedWish | None:
    try:
        wish_id = str(r["id"])
        gacha_type = str(r.get("gacha_type") or r.get("uigf_gacha_type"))
        time = parse_time(str(r["time"]))
    except (KeyError, ValueError, TypeError):
        return None
    if not wish_id.isdigit() or gacha_type not in VALID_TYPES:
        return None
    item_id = str(r.get("item_id") or "") or None
    item = catalog.by_id.get(item_id) if item_id else None
    if item is None and r.get("name"):
        item = catalog.items.get(str(r["name"]))
    # Files come in any language; our own (English) names say who's a standard 5★.
    name = item.name if item else r.get("name")
    item_type = item.kind.title() if item else r.get("item_type")
    rank = str(r.get("rank_type") or (item.rarity if item else ""))
    if not name or not item_type or not rank.isdigit():
        return None
    return ImportedWish(
        id=wish_id,
        uid=uid,
        gacha_type=gacha_type,
        time=time,
        name=str(name),
        item_type=str(item_type),
        rank=int(rank),
        item_id=item_id or (item.id if item else None),
    )


def export_uigf(accounts: list[tuple[str, str | None, list]], catalog: Catalog, app_version: str):
    """accounts: (uid, region, wish records with id/gacha_type/time/name/item_type/rank)."""
    hk4e = []
    for uid, region, records in accounts:
        rows = []
        for w in sorted(records, key=lambda w: int(w.id)):
            item = catalog.items.get(w.name)
            rows.append(
                {
                    "uigf_gacha_type": "301" if w.gacha_type == "400" else w.gacha_type,
                    "gacha_type": w.gacha_type,
                    "item_id": w.item_id or (item.id if item and item.id else ""),
                    "count": "1",
                    "time": w.time.strftime(TIME_FORMAT),
                    "name": w.name,
                    "item_type": w.item_type,
                    "rank_type": str(w.rank),
                    "id": w.id,
                }
            )
        hk4e.append(
            {
                "uid": uid,
                "timezone": int(utc_offset(region or region_for_uid(uid))),
                "lang": "en-us",
                "list": rows,
            }
        )
    return {
        "info": {
            "export_timestamp": int(datetime.now(UTC).timestamp()),
            "export_app": "Paimon's Planner",
            "export_app_version": app_version,
            "version": EXPORT_VERSION,
        },
        "hk4e": hk4e,
    }
