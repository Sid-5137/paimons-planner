"""Team engine: best teams from the roster, and "what if X joins?".

A rule-based estimate, not a damage simulation. A team's score combines:
- how strong its members are (level and build check),
- whether roles fit (one main damage dealer, sustain),
- elemental reactions and resonances,
- team rules stated in the kits themselves (Moonsign / Ascendant Gleam, Nightsoul,
  Lunar and Stellar reaction enablers, Hexerei) and hand-written rules (data/party_rules.yaml).
Every point comes with a reason the player can read.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

REACTIONS: dict[frozenset[str], tuple[str, int]] = {
    frozenset({"Pyro", "Hydro"}): ("Vaporize", 10),
    frozenset({"Pyro", "Cryo"}): ("Melt", 9),
    frozenset({"Hydro", "Cryo"}): ("Freeze", 8),
    frozenset({"Electro", "Dendro"}): ("Aggravate", 8),
    frozenset({"Hydro", "Dendro"}): ("Bloom", 7),
    frozenset({"Electro", "Hydro"}): ("Electro-Charged", 6),
    frozenset({"Pyro", "Electro"}): ("Overloaded", 5),
    frozenset({"Cryo", "Electro"}): ("Superconduct", 3),
    frozenset({"Pyro", "Dendro"}): ("Burning", 3),
}
SWIRLABLE = frozenset({"Pyro", "Hydro", "Electro", "Cryo"})
SPECIAL_REACTION_ELEMENTS = {
    "Lunar-Charged": frozenset({"Electro", "Hydro"}),
    "Lunar-Bloom": frozenset({"Dendro", "Hydro"}),
    "Lunar-Crystallize": frozenset({"Geo", "Hydro"}),
    "Stellar-Swirl": frozenset({"Anemo", "Cryo"}),
    "Stellar-Conduct": frozenset({"Cryo", "Electro"}),
}
RESONANCE = {
    "Pyro": "more ATK",
    "Hydro": "more HP",
    "Cryo": "more Crit Rate on frozen or Cryo-hit enemies",
    "Electro": "extra energy",
    "Geo": "stronger shields and damage",
    "Dendro": "more Elemental Mastery",
    "Anemo": "faster cooldowns",
}


UNDERBUILT = 0.45  # below this, a levelled character is held back by gear or talents


# How much each resonance is worth: Pyro's +25% ATK matters far more than Anemo's
# slightly shorter cooldowns.
RESONANCE_POINTS = {
    "Pyro": 4,
    "Cryo": 3,
    "Geo": 3,
    "Dendro": 3,
    "Hydro": 2,
    "Electro": 2,
    "Anemo": 1,
}
# Points for a met rule that is a real synergy (e.g. an element-only buff turned on).
RULE_BONUS = {"only_elements": 6, "element_count": 4, "needs_elements": 4, "any": 4}


@dataclass(frozen=True)
class Member:
    name: str
    element: str
    role: str  # dps | sub_dps | support | healer | shielder
    power: float  # 0..1: everything invested (see recommend.build.investment); 0 = unbuilt
    heals: bool = False
    shields: bool = False
    rarity: int = 4
    support: int = 2  # 0..10: how much the character raises the team when built
    team: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)
    rules: tuple[dict[str, Any], ...] = field(default=(), hash=False, compare=False)
    owned: bool = True
    level: int = 0  # 0 when unknown (a character you don't own yet)
    constellation: int = 0
    icon: str | None = field(default=None, hash=False, compare=False)


@dataclass
class TeamResult:
    members: tuple[str, ...]
    score: int
    label: str
    pros: list[str]
    cons: list[str]


def score_team(members: tuple[Member, ...], enablers: dict[str, list[str]]) -> TeamResult:
    pros: list[str] = []
    cons: list[str] = []
    elements = [m.element for m in members]
    present = set(elements)
    counts = Counter(elements)

    # Strength: every member's investment counts; the main damage dealer counts most.
    carriers = sorted((m for m in members if m.role in ("dps", "sub_dps")), key=lambda m: -m.power)
    carry = carriers[0] if carriers else max(members, key=lambda m: m.power)
    score = 34 * carry.power * (1.0 if carriers else 0.6)
    others = [m for m in members if m is not carry]
    score += 24 * sum(m.power for m in others) / len(others)

    # Supports that multiply the carry's damage or keep the team safe.
    boost = sum(m.support / 10 * m.power for m in others) * 14
    score += min(boost, 26)
    best_support = max(others, key=lambda m: m.support * m.power)
    if best_support.support >= 7 and best_support.power >= 0.5:
        pros.append(f"{best_support.name} gives the team a big boost.")

    for m in members:
        if m.owned and 0 < m.level < 40:
            cons.append(f"{m.name} is only level {m.level}.")
        elif m.owned and m.level and m.power < UNDERBUILT:
            cons.append(f"{m.name} needs more investment (weapon, talents or artifacts).")

    on_field = [m for m in members if m.role == "dps"]
    if len(on_field) >= 2:
        score -= 7 * (len(on_field) - 1)
        cons.append(f"{on_field[0].name} and {on_field[1].name} both want to be on the field.")

    sustain = [m for m in members if m.heals or m.shields or m.role in ("healer", "shielder")]
    if sustain:
        score += 8
        pros.append(f"{sustain[0].name} keeps the team alive.")
    else:
        score -= 6
        cons.append("No healer or shield.")

    label = "Mono " + elements[0] if len(present) == 1 else "Mixed"
    found = sorted(
        {
            REACTIONS[frozenset(p)]
            for p in combinations(sorted(present), 2)
            if frozenset(p) in REACTIONS
        },
        key=lambda r: -r[1],
    )
    if found:
        score += found[0][1] + (found[1][1] / 3 if len(found) > 1 else 0)
        label = found[0][0]
        pros.append(f"{found[0][0]} reactions.")
    swirl_targets = sorted((present - {"Anemo"}) & SWIRLABLE)
    if "Anemo" in present and swirl_targets:
        score += 4
        pros.append(f"Swirl spreads {', '.join(swirl_targets)}.")
    if not found and not ("Anemo" in present and swirl_targets):
        score -= 4
        cons.append("Few elemental reactions.")

    for element, n in counts.items():
        if n >= 2 and element in RESONANCE:
            score += RESONANCE_POINTS[element]
            pros.append(f"{element} resonance: {RESONANCE[element]}.")

    # Special reactions a teammate turns on (Lunar in Nod-Krai, Stellar in Snezhnaya).
    active: dict[str, list[str]] = {}
    for m in members:
        for reaction in m.team.get("enables", []):
            if SPECIAL_REACTION_ELEMENTS.get(reaction, frozenset()) <= present:
                active.setdefault(reaction, []).append(m.name)
    for reaction, names in active.items():
        score += 6
        label = reaction
        pros.append(f"{reaction} is on ({' and '.join(names)}).")
    for m in members:
        for reaction in m.team.get("wants_reactions", []):
            if reaction in active:
                score += 5
            else:
                need = SPECIAL_REACTION_ELEMENTS.get(reaction, frozenset())
                who = ", ".join(n for n in enablers.get(reaction, []) if n != m.name)[:80]
                score -= 8
                cons.append(
                    f"{m.name} needs {reaction}: add "
                    f"{who or 'an enabler'} and {' + '.join(sorted(need))}."
                )
        for reaction in m.team.get("works_with_reactions", []):
            if reaction in active:
                score += 2

    # Moonsign (Nod-Krai): each Moonsign character raises the level; Ascendant Gleam needs 2.
    moonsign = sum(1 for m in members if m.team.get("moonsign"))
    gleam = [m for m in members if m.team.get("ascendant_gleam")]
    if gleam:
        if moonsign >= 2:
            score += 5 + 2 * (len(gleam) - 1)
            pros.append(f"Ascendant Gleam: {moonsign} Moonsign characters power up Nod-Krai kits.")
        else:
            score -= 8 * len(gleam)
            names = ", ".join(m.name for m in gleam)
            cons.append(f"{names} need a second Moonsign (Nod-Krai) character for Ascendant Gleam.")

    # Nightsoul (Natlan): more Natlan characters, more Nightsoul Bursts.
    natlan = [m for m in members if m.team.get("nightsoul")]
    if len(natlan) >= 2:
        score += 3 + len(natlan)
        pros.append(f"{len(natlan)} Natlan characters trigger Nightsoul Bursts more often.")
    elif len(natlan) == 1 and natlan[0] is carry:
        score -= 3
        cons.append(f"{natlan[0].name} is stronger with another Natlan character.")

    # Hexerei
    if (
        any(m.team.get("wants_hexerei") for m in members)
        and sum(1 for m in members if m.team.get("hexerei_member")) >= 2
    ):
        score += 4
        pros.append("A Hexerei teammate upgrades Nicole's buff instantly.")

    for m in members:
        for rule in m.rules:
            ok = _rule_met(rule, m, members, counts)
            reason = rule.get("reason")
            kind = rule["kind"]
            if ok:
                # Basic needs (something to swirl, a healer) are expected, not a bonus.
                score += RULE_BONUS.get(kind, 0)
                if reason and kind in ("only_elements", "element_count", "any"):
                    pros.append(reason)
            else:
                score -= (
                    6 if kind in ("needs_swirl_partner", "only_elements", "needs_healer") else 3
                )
                if kind == "needs_swirl_partner":
                    cons.append(f"{m.name} has nothing to swirl (no Pyro, Hydro, Electro or Cryo).")
                elif reason:
                    cons.append(reason)

    return TeamResult(
        members=tuple(m.name for m in members),
        score=int(max(0, min(100, round(score)))),
        label=label,
        pros=_dedupe(pros),
        cons=_dedupe(cons),
    )


def _rule_met(rule: dict[str, Any], me: Member, members, counts: Counter) -> bool:
    kind = rule["kind"]
    others = [m for m in members if m is not me]
    if kind == "needs_swirl_partner":
        return any(m.element in SWIRLABLE for m in others)
    if kind == "needs_healer":
        return any(m.heals for m in others)
    if kind == "only_elements":
        return all(m.element in rule["elements"] for m in members)
    if kind == "needs_elements":
        return sum(1 for m in others if m.element in rule["elements"]) >= rule["at_least"]
    if kind == "element_count":
        return counts.get(rule["element"], 0) >= rule["at_least"]
    if kind == "any":
        return any(_rule_met(r, me, members, counts) for r in rule["rules"])
    return True


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    return [x for x in items if not (x in seen or seen.add(x))]


def candidate_pool(members: list[Member], limit: int = 14) -> list[Member]:
    usable = [m for m in members if m.power > 0]
    return sorted(usable, key=lambda m: -m.power)[:limit]


def best_teams(
    members: list[Member],
    enablers: dict[str, list[str]],
    k: int = 5,
    must: tuple[Member, ...] = (),
    pool_limit: int = 14,
) -> list[TeamResult]:
    """The `k` best varied teams from `members`; every team includes all of `must`."""
    fixed = {m.name for m in must}
    pool = [m for m in candidate_pool(members, pool_limit) if m.name not in fixed]
    need = 4 - len(must)
    if need < 0 or len(pool) < need:
        return []
    results = [score_team((*must, *rest), enablers) for rest in combinations(pool, need)]
    results.sort(key=lambda r: -r.score)
    picked: list[TeamResult] = []
    for r in results:
        # Keep suggestions varied: each new team shares at most 2 members with earlier picks.
        if all(len(set(r.members) & set(p.members)) <= 2 for p in picked):
            picked.append(r)
        if len(picked) >= k:
            break
    return picked


_UNSET: Any = object()


def what_if(
    members: list[Member],
    candidates: list[Member],
    enablers: dict[str, list[str]],
    before: TeamResult | None = _UNSET,
) -> dict[str, Any]:
    """Best team now vs. the best team that includes all `candidates` (1 or 2 characters).

    Pass `before` (the current best team, or None) when asking about many candidates, so
    it's worked out once."""
    if before is _UNSET:
        found = best_teams(members, enablers, k=1)
        before = found[0] if found else None
    base = before
    with_them = best_teams(members, enablers, k=1, must=tuple(candidates))
    if not with_them:
        return {"before": base, "after": None, "delta": 0, "replaced": []}
    after = with_them[0]
    delta = after.score - (base.score if base else 0)
    replaced = [n for n in (base.members if base else ()) if n not in after.members]
    return {"before": base, "after": after, "delta": delta, "replaced": replaced}
