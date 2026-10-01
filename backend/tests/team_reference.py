"""The team search and Abyss/Theater planners exactly as they were before the speed-up
(commit 08ddb4f), kept as a reference: tests check that the fast versions in app/recommend
return the very same results. Scoring tables are imported, so the rules stay shared.
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any

from app.recommend.endgame import AbyssPlan, Focus, HalfPlan, fit
from app.recommend.teams import (
    REACTIONS,
    RESONANCE,
    RESONANCE_POINTS,
    RULE_BONUS,
    SPECIAL_REACTION_ELEMENTS,
    SWIRLABLE,
    UNDERBUILT,
    Member,
    TeamResult,
)


def score_team(members: tuple[Member, ...], enablers: dict[str, list[str]]) -> TeamResult:
    pros: list[str] = []
    cons: list[str] = []
    elements = [m.element for m in members]
    present = set(elements)
    counts = Counter(elements)

    carriers = sorted((m for m in members if m.role in ("dps", "sub_dps")), key=lambda m: -m.power)
    carry = carriers[0] if carriers else max(members, key=lambda m: m.power)
    score = 34 * carry.power * (1.0 if carriers else 0.6)
    others = [m for m in members if m is not carry]
    score += 24 * sum(m.power for m in others) / len(others)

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

    natlan = [m for m in members if m.team.get("nightsoul")]
    if len(natlan) >= 2:
        score += 3 + len(natlan)
        pros.append(f"{len(natlan)} Natlan characters trigger Nightsoul Bursts more often.")
    elif len(natlan) == 1 and natlan[0] is carry:
        score -= 3
        cons.append(f"{natlan[0].name} is stronger with another Natlan character.")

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
    fixed = {m.name for m in must}
    pool = [m for m in candidate_pool(members, pool_limit) if m.name not in fixed]
    need = 4 - len(must)
    if need < 0 or len(pool) < need:
        return []
    results = [score_team((*must, *rest), enablers) for rest in combinations(pool, need)]
    results.sort(key=lambda r: -r.score)
    picked: list[TeamResult] = []
    for r in results:
        if all(len(set(r.members) & set(p.members)) <= 2 for p in picked):
            picked.append(r)
        if len(picked) >= k:
            break
    return picked


def abyss_plan(
    members: list[Member],
    enablers: dict[str, list[str]],
    first: Focus,
    second: Focus,
    pool_limit: int = 16,
    shortlist: int = 250,
) -> AbyssPlan:
    pool = candidate_pool(members, pool_limit)
    by_name = {m.name: m for m in pool}
    if len(pool) < 4:
        return AbyssPlan(None, None, "Level at least 4 characters to 20+ to plan the Abyss.")
    teams = [score_team(combo, enablers) for combo in combinations(pool, 4)]

    def ranked(focus: Focus) -> list[HalfPlan]:
        plans = [HalfPlan(t, fit(tuple(by_name[n] for n in t.members), focus)) for t in teams]
        plans.sort(key=lambda p: -p.value)
        return plans[:shortlist]

    firsts, seconds = ranked(first), ranked(second)
    if len(pool) < 8:
        return AbyssPlan(
            firsts[0],
            None,
            f"You have {len(pool)} levelled characters; the Abyss needs 8 (two teams of four). "
            "Here's your best team for the first half.",
        )
    best: tuple[tuple[int, int], HalfPlan, HalfPlan] | None = None
    for a in firsts:
        if best and a.value < best[0][0]:
            break
        used = set(a.team.members)
        b = next((p for p in seconds if used.isdisjoint(p.team.members)), None)
        if b is None:
            continue
        key = (min(a.value, b.value), a.value + b.value)
        if best is None or key > best[0]:
            best = (key, a, b)
    if best is None:
        return AbyssPlan(firsts[0], None, "Couldn't find two teams without sharing characters.")
    return AbyssPlan(best[1], best[2])


def disjoint_teams(
    members: list[Member], enablers: dict[str, list[str]], count: int, pool_limit: int = 16
) -> list[TeamResult]:
    left = list(members)
    picked: list[TeamResult] = []
    for _ in range(count):
        pool = candidate_pool(left, pool_limit)
        if len(pool) < 4:
            break
        best = max((score_team(c, enablers) for c in combinations(pool, 4)), key=lambda r: r.score)
        picked.append(best)
        left = [m for m in left if m.name not in best.members]
    return picked
