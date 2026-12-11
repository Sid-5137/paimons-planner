"""Enka.Network: a player's in-game showcase (up to 12 characters with full builds), looked
up by UID with no login. https://api.enka.network

Enka's `ttl` says how many seconds until it will refresh a UID's showcase; we don't ask
again before then, and we identify ourselves with a User-Agent. Characters come back in
the same shape as HoYoLAB rosters (see sources/hoyolab.normalize_character), so every
page works with either.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

from app.gamedata.catalog import Catalog
from app.sources.common import SourceError

ENKA_URL = "https://enka.network/api/uid/{uid}/"
ERRORS = {
    400: ("bad_uid", "That doesn't look like a valid UID."),
    404: ("not_found", "No player has that UID."),
    424: ("maintenance", "Genshin Impact is under maintenance. Try again after it ends."),
    429: ("rate_limited", "Enka.Network is busy right now. Try again in a minute."),
}
# Artifact and weapon stats: Enka's FIGHT_PROP id → (HoYoLAB-style name, is a percentage).
STATS = {
    "FIGHT_PROP_HP": ("HP", False),
    "FIGHT_PROP_HP_PERCENT": ("HP", True),
    "FIGHT_PROP_ATTACK": ("ATK", False),
    "FIGHT_PROP_ATTACK_PERCENT": ("ATK", True),
    "FIGHT_PROP_BASE_ATTACK": ("Base ATK", False),
    "FIGHT_PROP_DEFENSE": ("DEF", False),
    "FIGHT_PROP_DEFENSE_PERCENT": ("DEF", True),
    "FIGHT_PROP_CRITICAL": ("CRIT Rate", True),
    "FIGHT_PROP_CRITICAL_HURT": ("CRIT DMG", True),
    "FIGHT_PROP_CHARGE_EFFICIENCY": ("Energy Recharge", True),
    "FIGHT_PROP_ELEMENT_MASTERY": ("Elemental Mastery", False),
    "FIGHT_PROP_HEAL_ADD": ("Healing Bonus", True),
    "FIGHT_PROP_PHYSICAL_ADD_HURT": ("Physical DMG Bonus", True),
    "FIGHT_PROP_FIRE_ADD_HURT": ("Pyro DMG Bonus", True),
    "FIGHT_PROP_ELEC_ADD_HURT": ("Electro DMG Bonus", True),
    "FIGHT_PROP_WATER_ADD_HURT": ("Hydro DMG Bonus", True),
    "FIGHT_PROP_GRASS_ADD_HURT": ("Dendro DMG Bonus", True),
    "FIGHT_PROP_WIND_ADD_HURT": ("Anemo DMG Bonus", True),
    "FIGHT_PROP_ROCK_ADD_HURT": ("Geo DMG Bonus", True),
    "FIGHT_PROP_ICE_ADD_HURT": ("Cryo DMG Bonus", True),
}
# Character totals in fightPropMap (percentages there are fractions: 0.5 = 50%).
TOTALS = {
    "2000": ("Max HP", False),
    "2001": ("ATK", False),
    "2002": ("DEF", False),
    "20": ("CRIT Rate", True),
    "22": ("CRIT DMG", True),
    "23": ("Energy Recharge", True),
    "28": ("Elemental Mastery", False),
    "26": ("Healing Bonus", True),
    "30": ("Physical DMG Bonus", True),
    "40": ("Pyro DMG Bonus", True),
    "41": ("Electro DMG Bonus", True),
    "42": ("Hydro DMG Bonus", True),
    "43": ("Dendro DMG Bonus", True),
    "44": ("Anemo DMG Bonus", True),
    "45": ("Geo DMG Bonus", True),
    "46": ("Cryo DMG Bonus", True),
}
SLOTS = {
    "EQUIP_BRACER": 1,
    "EQUIP_NECKLACE": 2,
    "EQUIP_SHOES": 3,
    "EQUIP_RING": 4,
    "EQUIP_DRESS": 5,
}
SLOT_NAME = {
    1: "Flower of Life",
    2: "Plume of Death",
    3: "Sands of Eon",
    4: "Goblet of Eonothem",
    5: "Circlet of Logos",
}
# The Traveler's element, by the end of their skill depot: 5xx for Aether, 7xx for Lumine.
TRAVELER_DEPOTS = {
    2: "Pyro",
    3: "Hydro",
    4: "Anemo",
    5: "Cryo",
    6: "Geo",
    7: "Electro",
    8: "Dendro",
}


def traveler_element(depot: int) -> str:
    return TRAVELER_DEPOTS.get(depot % 100, "Anemo")


TRAVELERS = {"10000005", "10000007"}


@dataclass
class Showcase:
    nickname: str | None
    adventure_rank: int | None
    world_level: int | None
    abyss: str | None  # deepest Spiral Abyss chamber, e.g. "12-3"
    ttl: int
    characters: list[dict[str, Any]] = field(default_factory=list)
    hidden: bool = False  # the player shows no characters (or hides their details)


def _stat(prop: str, value: float) -> dict[str, str] | None:
    known = STATS.get(prop)
    if known is None:
        return None
    name, pct = known
    return {"name": name, "value": f"{value:.1f}%" if pct else f"{round(value)}"}


def _value(d: dict[str, Any]) -> float:
    return float(d.get("statValue", d.get("propValue", 0)) or 0)


def _artifact(equip: dict[str, Any], set_by_icon: dict[str, str]) -> dict[str, Any] | None:
    flat = equip.get("flat") or {}
    slot = SLOTS.get(flat.get("equipType", ""))
    if slot is None:
        return None
    base = (flat.get("icon") or "").rsplit("_", 1)[0]
    main = flat.get("reliquaryMainstat") or {}
    main_stat = _stat(main.get("mainPropId", ""), _value(main))
    return {
        "slot": slot,
        "slot_name": SLOT_NAME[slot],
        "name": "",
        "set": set_by_icon.get(base, ""),
        "rarity": int(flat.get("rankLevel", 5)),
        "level": max(0, int((equip.get("reliquary") or {}).get("level", 1)) - 1),
        "main_stat": main_stat or {"name": "", "value": ""},
        "sub_stats": [
            {**s, "rolls": None}
            for s in (
                _stat(sub.get("appendPropId", ""), _value(sub))
                for sub in flat.get("reliquarySubstats") or []
            )
            if s
        ],
    }


def _weapon(equip: dict[str, Any], catalog: Catalog) -> dict[str, Any]:
    flat = equip.get("flat") or {}
    item = catalog.by_id.get(str(equip.get("itemId")))
    weapon = equip.get("weapon") or {}
    stats = flat.get("weaponStats") or []
    affix = weapon.get("affixMap") or {}
    return {
        "name": item.name if item else "",
        "rarity": int(flat.get("rankLevel", 3)),
        "level": int(weapon.get("level", 1)),
        "refinement": int(next(iter(affix.values()), 0)) + 1,
        "main_stat": _stat(stats[0].get("appendPropId", ""), _value(stats[0])) if stats else None,
        "sub_stat": _stat(stats[1].get("appendPropId", ""), _value(stats[1]))
        if len(stats) > 1
        else None,
    }


def _character(a: dict[str, Any], catalog: Catalog, set_by_icon: dict[str, str]):
    avatar_id = str(a.get("avatarId"))
    if avatar_id in TRAVELERS:
        name, rarity = "Traveler", 5
        element = traveler_element(int(a.get("skillDepotId", 0)))
        kit: dict[str, Any] = {}
    else:
        item = catalog.by_id.get(avatar_id)
        if item is None or item.kind != "character":
            return None  # a character newer than our game data
        name, rarity, element, kit = item.name, item.rarity, item.element, item.kit or {}
    props = a.get("propMap") or {}
    skills = a.get("skillLevelMap") or {}
    ids, names = kit.get("talent_ids") or {}, kit.get("talent_names") or {}
    talents = [
        {"name": names.get(key) or key, "level": int(skills.get(str(ids.get(key)), 1))}
        for key in ("normal", "skill", "burst")
        if ids.get(key)
    ]
    equips = a.get("equipList") or []
    weapon = next(
        (e for e in equips if (e.get("flat") or {}).get("itemType") == "ITEM_WEAPON"), None
    )
    fight = a.get("fightPropMap") or {}
    stats = {}
    for key, (label, pct) in TOTALS.items():
        if key in fight:
            v = float(fight[key])
            stats[label] = f"{v * 100:.1f}%" if pct else f"{round(v)}"
    return {
        "id": avatar_id,
        "name": name,
        "element": element,
        "rarity": rarity,
        "level": int((props.get("4001") or {}).get("val", 1)),
        "constellation": len(a.get("talentIdList") or []),
        "friendship": int((a.get("fetterInfo") or {}).get("expLevel", 0)),
        "weapon": _weapon(weapon, catalog)
        if weapon
        else {"name": "", "rarity": 1, "level": 1, "refinement": 1},
        "talents": talents,
        "artifacts": [
            art for art in (_artifact(e, set_by_icon) for e in equips) if art is not None
        ],
        "stats": stats,
    }


def normalize_showcase(data: dict[str, Any], catalog: Catalog) -> Showcase:
    info = data.get("playerInfo") or {}
    set_by_icon = {
        (s.get("icon") or "").rsplit("_", 1)[0]: s["name"]
        for s in catalog.artifact_sets
        if s.get("icon")
    }
    avatars = data.get("avatarInfoList") or []
    characters = [c for c in (_character(a, catalog, set_by_icon) for a in avatars) if c]
    floor, chamber = info.get("towerFloorIndex"), info.get("towerLevelIndex")
    return Showcase(
        nickname=info.get("nickname"),
        adventure_rank=info.get("level"),
        world_level=info.get("worldLevel"),
        abyss=f"{floor}-{chamber}" if floor and chamber else None,
        ttl=int(data.get("ttl") or 60),
        characters=characters,
        hidden=not avatars,
    )


async def fetch_showcase(client: httpx.AsyncClient, uid: str, catalog: Catalog) -> Showcase:
    try:
        r = await client.get(ENKA_URL.format(uid=uid), timeout=20, follow_redirects=True)
    except httpx.HTTPError:
        raise SourceError("unreachable", "Couldn't reach Enka.Network. Try again later.") from None
    if r.status_code != 200:
        code, message = ERRORS.get(
            r.status_code, ("enka_error", "Enka.Network had a problem. Try again later.")
        )
        raise SourceError(code, message)
    return normalize_showcase(r.json(), catalog)
