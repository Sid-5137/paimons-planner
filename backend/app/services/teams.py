"""Build team-engine inputs from the synced roster and the catalog."""

from __future__ import annotations

from typing import Any

from app.gamedata.catalog import Catalog
from app.recommend.build import BuildCheck, check_build
from app.recommend.teams import Member, power_of

ASSUMED_POWER = 0.85  # a newly pulled character, levelled to ~80 with decent gear
DEFAULT_SUPPORT = 3


def enablers_map(catalog: Catalog) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in catalog.items.values():
        for reaction in ((item.kit or {}).get("team") or {}).get("enables", []):
            out.setdefault(reaction, []).append(item.name)
    return out


def to_member(
    catalog: Catalog,
    name: str,
    element: str,
    rarity: int,
    power: float,
    owned: bool,
    level: int = 0,
) -> Member:
    item = catalog.items.get(name)
    kit = (item.kit if item else None) or {}
    profile = catalog.profile_for(name, element)
    return Member(
        name=name,
        element=element,
        role=profile.role,
        power=power,
        heals=bool(kit.get("heals")) or profile.role == "healer",
        shields=bool(kit.get("shields")) or profile.role == "shielder",
        rarity=rarity,
        support=int(catalog.support_value.get(name, DEFAULT_SUPPORT)),
        team=kit.get("team") or {},
        rules=tuple(catalog.party_rules.get(name, []) or []),
        owned=owned,
        level=level,
    )


def roster_members(
    catalog: Catalog, roster: list[dict[str, Any]], adventure_rank: int | None
) -> tuple[list[Member], dict[str, BuildCheck]]:
    members, checks = [], {}
    for c in roster:
        item = catalog.items.get(c["name"])
        names = ((item.kit or {}).get("talent_names")) if item else None
        profile = catalog.profile_for(c["name"], c["element"])
        check = check_build(c, profile, adventure_rank=adventure_rank, talent_names=names)
        checks[c["name"]] = check
        power = power_of(c["level"], check.score if check.grade != "-" else None, check.status)
        members.append(
            to_member(catalog, c["name"], c["element"], c["rarity"], power, True, int(c["level"]))
        )
    return members, checks


def candidate(catalog: Catalog, name: str) -> Member | None:
    item = catalog.items.get(name)
    if item is None or item.kind != "character" or not item.element:
        return None
    return to_member(catalog, name, item.element, item.rarity, ASSUMED_POWER, False)
