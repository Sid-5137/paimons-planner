"""Artifact sets for characters without a curated profile, picked from each set's own bonus
text (data/artifact_sets.yaml). Our own heuristic: it matches a set's bonuses to what the
character is (element, scaling stat, role, burst cost, weapon) and to the team mechanics in
their kit (Moonsign/Lunar, Nightsoul, Stellar, Hexerei). Curated profiles always win.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

FIVE_STAR_FROM = 14000  # set ids below this are sets whose best pieces are 4★
WEAPONS = ("Sword", "Claymore", "Polearm", "Catalyst", "Bow")
STAT_BONUS = {"atk": "ATK +", "hp": "HP +", "def": "DEF +", "em": "Elemental Mastery by"}
PARTY_BUFF = re.compile(r"all (nearby )?party members", re.IGNORECASE)
ELEMENTS = ("Pyro", "Hydro", "Electro", "Cryo", "Anemo", "Geo", "Dendro")
MECHANIC = 7  # points for a set built around a mechanic in the character's kit
LUNAR_REACTIONS = ("Lunar-Charged", "Lunar-Bloom", "Lunar-Crystallize")
GENERIC_LUNAR = re.compile(r"Lunar Reaction|Moonsign", re.IGNORECASE)
ELEMENT_BONUS = re.compile(r"\b(" + "|".join(ELEMENTS) + r") DMG Bonus")


@dataclass(frozen=True)
class Wearer:
    element: str
    scaling: str  # atk | hp | def | em
    role: str  # dps | sub_dps | support | healer | shielder
    weapon_type: str | None = None
    burst_cost: int | None = None
    physical: bool = False
    team: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)


def set_id(s: dict[str, Any]) -> int:
    m = re.search(r"_(\d+)_\d+$", s.get("icon") or "")
    return int(m.group(1)) if m else 0


def candidates(sets: list[dict[str, Any]], rules: dict[str, Any]) -> list[dict[str, Any]]:
    skip = set(rules.get("unobtainable") or []) | set(rules.get("situational") or [])
    return [
        s
        for s in sets
        if set_id(s) >= FIVE_STAR_FROM
        and list(s.get("pieces") or []) == [2, 4]
        and s["name"] not in skip
    ]


def score(s: dict[str, Any], w: Wearer) -> float:
    bonuses = list(s.get("bonuses") or []) + ["", ""]
    two, four = bonuses[0], bonuses[1]
    text = f"{two} {four}"
    damage = w.role in ("dps", "sub_dps")
    team = w.team or {}
    reactions = {
        *team.get("enables", []),
        *team.get("wants_reactions", []),
        *team.get("works_with_reactions", []),
    }
    lunar = team.get("moonsign") or any(r.startswith("Lunar") for r in reactions)
    stellar = any(r.startswith("Stellar") for r in reactions)

    pts = 0.0
    if f"{w.element} DMG" in two:
        pts += 6 if damage else 3
    if STAT_BONUS.get(w.scaling, "~") in two:
        pts += 4 if w.scaling == "em" else 3
    if w.role == "healer" and "Heal" in two:
        pts += 7
    if w.role == "shielder" and "Shield" in text:
        pts += 5
    if not damage and PARTY_BUFF.search(four):
        pts += 4
    if (w.burst_cost or 0) >= 70 and "Energy Recharge" in two:
        pts += 4 if (w.burst_cost or 0) >= 80 else 3
    if damage and "CRIT Rate" in four:
        pts += 1  # carry sets over support sets of the same kind
    if damage and (w.burst_cost or 0) >= 70 and "Elemental Burst DMG" in four:
        pts += 3  # big-burst damage dealers (Emblem-style sets)
    if not damage and "Using an Elemental Burst" in four:
        pts += 3  # supports that buff the party with their burst (Noblesse-style sets)
    if w.element == "Anemo" and "Swirl" in four:
        pts += 5  # the Anemo set: swirl damage and resistance shred
    # Mechanics named in the kit: a set made for them beats a plain elemental set. A set
    # naming one Lunar reaction counts only for characters in that reaction; one about
    # Lunar Reactions or Moonsign in general counts for every Moonsign character.
    named = [r for r in LUNAR_REACTIONS if r in four]
    if (named and any(r in reactions for r in named)) or (lunar and GENERIC_LUNAR.search(four)):
        pts += MECHANIC
    if team.get("nightsoul") and "Nightsoul" in text:
        pts += MECHANIC
    if stellar and "Stellar" in four:
        pts += MECHANIC
    if team.get("hexerei_member") and "Witch's Homework" in four:
        pts += MECHANIC
    # Sets that don't work for this character.
    if "Physical DMG" in two and not w.physical:
        pts -= 6
    if "Nightsoul" in text and not team.get("nightsoul"):
        pts -= 6
    if "Witch's Homework" in four and not team.get("hexerei_member"):
        pts -= 4
    # Sets built around a mechanic (no elemental 2-piece) do little without it.
    mechanic_set = not ELEMENT_BONUS.search(two)
    if mechanic_set and ("Lunar" in four or "Moonsign" in four) and not lunar:
        pts -= 4
    if mechanic_set and "Stellar" in four and not stellar:
        pts -= 4
    if any(e != w.element for e in ELEMENT_BONUS.findall(four)):
        pts -= 4  # the 4-piece boosts another element
    limited = [x for x in WEAPONS if x in four] if "uses a" in four else []
    if limited and w.weapon_type not in limited:
        pts -= 4
    return pts


def suggest(
    w: Wearer, sets: list[dict[str, Any]], rules: dict[str, Any], count: int = 2
) -> tuple[str, ...]:
    """The best `count` sets for this wearer (best first), or () if nothing fits. Ties go
    to the older set: those are broadly useful, while newer sets built for one mechanic
    already score through it."""
    ranked = sorted(
        ((score(s, w), set_id(s), s["name"]) for s in candidates(sets, rules)),
        key=lambda t: (-t[0], t[1]),
    )
    return tuple(name for pts, _, name in ranked[:count] if pts > 0)
