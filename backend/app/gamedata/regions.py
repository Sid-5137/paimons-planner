"""Game server regions, keyed the way the API names them.

UID prefix = every digit except the last 8 (10-digit UIDs have a two-digit prefix).
Wish times are server-local; America runs on a fixed UTC-5 with no daylight saving.
Source: genshin.py utility/uid.py (docs/research/wish-api.md).
"""

from __future__ import annotations

REGION_BY_PREFIX: dict[str, str] = {
    "1": "cn_gf01",
    "2": "cn_gf01",
    "3": "cn_gf01",
    "5": "cn_qd01",
    "6": "os_usa",
    "7": "os_euro",
    "8": "os_asia",
    "18": "os_asia",
    "9": "os_cht",
}

UTC_OFFSET: dict[str, float] = {
    "cn_gf01": 8,
    "cn_qd01": 8,
    "os_usa": -5,
    "os_euro": 1,
    "os_asia": 8,
    "os_cht": 8,
}

REGION_LABEL: dict[str, str] = {
    "cn_gf01": "China",
    "cn_qd01": "China (Bilibili)",
    "os_usa": "America",
    "os_euro": "Europe",
    "os_asia": "Asia",
    "os_cht": "TW, HK, MO",
}


def region_for_uid(uid: str) -> str | None:
    uid = uid.strip()
    if not uid.isdigit() or len(uid) < 9:
        return None
    return REGION_BY_PREFIX.get(uid[:-8])


def utc_offset(region: str | None) -> float:
    return UTC_OFFSET.get(region or "", 8)
