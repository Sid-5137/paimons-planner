"""Build team-engine inputs from the synced roster and the catalog."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.gamedata.catalog import Catalog
from app.recommend.build import (
    BuildCheck,
    check_build,
    investment,
    kit_rarity,
    level_cap,
    potential,
)
from app.recommend.teams import Member

DEFAULT_SUPPORT = 3


def enablers_map(catalog: Catalog) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for item in catalog.items.values():
        for reaction in ((item.kit or {}).get("team") or {}).get("enables", []):
            out.setdefault(reaction, []).append(item.name)
    for kit in catalog.traveler.values():
        for reaction in (kit.get("team") or {}).get("enables", []):
            if "Traveler" not in out.setdefault(reaction, []):
                out[reaction].append("Traveler")
    return out


def to_member(
    catalog: Catalog,
    name: str,
    element: str,
    rarity: int,
    power: float,
    owned: bool,
    level: int = 0,
    icon: str | None = None,
    constellation: int = 0,
) -> Member:
    kit = catalog.kit_for(name, element) or {}
    profile = catalog.profile_for(name, element)
    role = catalog.role_for(name, element)
    support = catalog.support_value.get(name, DEFAULT_SUPPORT)
    if name == "Traveler":  # their worth to a team changes with the element
        support = kit.get("support", support)
    return Member(
        name=name,
        element=element,
        role=profile.role,
        power=power,
        heals=bool(kit.get("heals")) or profile.role == "healer",
        shields=bool(kit.get("shields")) or profile.role == "shielder",
        rarity=rarity,
        support=int(support),
        team=kit.get("team") or {},
        rules=tuple(catalog.party_rules.get(name, []) or []),
        owned=owned,
        level=level,
        icon=icon,
        constellation=constellation,
        also=role.also,
        burst_cost=int(kit.get("burst_cost") or 0),
        battery="battery" in role.tags,
        off_field=role.role == "sub_dps" or "off_field" in role.tags,
        em_buffer=bool((kit.get("roles") or {}).get("em_buffer")),
        tags=role.tags,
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
        power = investment(c, profile, check, names)
        icon, _ = catalog.character_icons(c["name"], c.get("id"))
        members.append(
            to_member(
                catalog,
                c["name"],
                c["element"],
                c["rarity"],
                power,
                True,
                level=int(c["level"]),
                icon=icon,
                constellation=int(c.get("constellation", 0)),
            )
        )
    return members, checks


def candidate(catalog: Catalog, name: str, adventure_rank: int | None = None) -> Member | None:
    """A character you don't own, as if you pulled them and built them well for your AR."""
    item = catalog.items.get(name)
    if item is None or item.kind != "character" or not item.element:
        return None
    power = potential(item.rarity, 0, level_cap(adventure_rank))
    return to_member(catalog, name, item.element, item.rarity, power, False)


def potential_members(members: list[Member], adventure_rank: int | None) -> list[Member]:
    """Your characters as if each were built well up to your Adventure Rank's level cap."""
    cap = level_cap(adventure_rank)
    return [
        replace(
            m, power=max(m.power, potential(kit_rarity(m.name, m.rarity), m.constellation, cap))
        )
        for m in members
    ]
