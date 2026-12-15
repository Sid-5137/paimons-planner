"""The team search and Abyss/Theater planners exactly as they were before the speed-up
(commit b070265), kept as a reference: tests check that the fast versions in app/recommend
return the very same results. Scoring tables are imported, so the rules stay shared; the
reaction rules (2026-10, Lunar/Stellar weights) are re-written here plainly to match.
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any

from app.recommend.endgame import AbyssPlan, Focus, HalfPlan, fit
from app.recommend.teams import (
    BASE_REACTIONS,
    CARRY_INTERFERES,
    CONTRIBUTORS_BONUS,
    EM_SCALED,
    EM_SHARER_POINTS,
    HELPING_PAIRS,
    HIGH_BURST,
    INTERFERENCE,
    INTERFERENCE_FLOOR,
    INTERFERES,
    NO_OFF_FIELD_SOURCE,
    OFF_CARRY,
    POINTS_PER_WEIGHT,
    QUICKEN_FAMILY,
    RESONANCE,
    RESONANCE_POINTS,
    RULE_BONUS,
    SECOND_SHARE,
    SLOW_BURST_PENALTY,
    SPECIAL_OFF_CARRY,
    SPECIAL_REACTIONS,
    SUPPORT_REACTIONS,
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

    main = sorted((m for m in members if m.role == "dps"), key=lambda m: -m.power)
    flex = sorted((m for m in members if "dps" in m.also), key=lambda m: -m.power)
    carriers = (
        main
        or flex
        or sorted((m for m in members if m.role in ("dps", "sub_dps")), key=lambda m: -m.power)
    )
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

    for m in members:
        if m.burst_cost >= HIGH_BURST and not m.battery:
            helpers = [o for o in members if o is not m and (o.battery or o.element == m.element)]
            if not helpers:
                score -= SLOW_BURST_PENALTY
                cons.append(
                    f"{m.name}'s burst costs {m.burst_cost} Energy, with no battery or "
                    f"{m.element} teammate to charge it."
                )

    def in_way(name):
        return INTERFERES.get(name, frozenset()) & present

    def interference(name):
        n = len(in_way(name))
        if not n:
            return 1.0
        factor = max(INTERFERENCE_FLOOR, 1 - INTERFERENCE * n)
        if carry.element in INTERFERES.get(name, frozenset()):
            factor *= CARRY_INTERFERES  # the carry's own element fights the reaction
        return factor

    def fed_off_field(r):
        other = r.elements - {carry.element}
        return not other or any(
            m is not carry and (m.off_field or m.role == "sub_dps") and m.element in other
            for m in members
        )

    label = "Mono " + elements[0] if len(present) == 1 else "Mixed"
    active: dict[str, list[str]] = {}
    for m in members:
        for reaction in m.team.get("enables", []):
            if reaction in SPECIAL_REACTIONS and SPECIAL_REACTIONS[reaction].elements <= present:
                active.setdefault(reaction, []).append(m.name)
    replaced = set()
    for reaction in active:
        replaced |= SPECIAL_REACTIONS[reaction].replaces
    stellar_swirl = "Stellar-Swirl" in active
    options = []  # (value, reaction, feeds the carry)
    for reaction in active:
        r = SPECIAL_REACTIONS[reaction]
        team = carry.team
        feeds = carry.element in r.elements or any(
            reaction in team.get(k, [])
            for k in ("enables", "wants_reactions", "works_with_reactions")
        )
        value = r.weight * (1.0 if feeds else SPECIAL_OFF_CARRY)
        if r.contributors and sum(1 for e in elements if e in r.elements) >= 3:
            value += CONTRIBUTORS_BONUS
        options.append((value * interference(reaction), r, feeds))
    for r in BASE_REACTIONS:
        if not r.elements <= present or r.name in replaced:
            continue
        if r.name in ("Swirl", "Crystallize") and not present & SWIRLABLE:
            continue
        if r.name == "Swirl" and stellar_swirl and not present & SWIRLABLE - {"Cryo"}:
            continue
        feeds = not r.carry or carry.element in r.carry
        value = r.weight * (1.0 if feeds else OFF_CARRY) * interference(r.name)
        if r.carry and feeds and not fed_off_field(r):
            value *= NO_OFF_FIELD_SOURCE
        options.append((value, r, feeds))
    options.sort(key=lambda o: (o[1].name == "Swirl", -o[0]))
    special = bool(options) and options[0][1].converter

    def helps(head, other):  # a second reaction that doesn't split the headline's element
        if head.name in SUPPORT_REACTIONS or other.name in SUPPORT_REACTIONS:
            return True
        if head.name in QUICKEN_FAMILY and other.name in QUICKEN_FAMILY:
            return True
        if frozenset({head.name, other.name}) in HELPING_PAIRS:
            return True
        return not head.elements & other.elements

    if options:
        helpers = [o for o in options[1:] if helps(options[0][1], o[1])]
        shown = [options[0], *helpers[:1]]
        top = options[0][0] + (SECOND_SHARE * helpers[0][0] if helpers else 0)
        score += POINTS_PER_WEIGHT * top
        label = options[0][1].shown
        for _, r, _ in shown:
            if r.converter:
                pros.append(f"{r.shown} is on ({' and '.join(active[r.name])}).")
            elif r.name == "Swirl":
                spread = sorted(present & SWIRLABLE - ({"Cryo"} if stellar_swirl else set()))
                pros.append(f"Swirl spreads {', '.join(spread)}.")
            else:
                pros.append(f"{r.shown} reactions.")
        best = options[0][1]
        if not options[0][2]:
            cons.append(f"{carry.name} (the main damage dealer) doesn't take part in {best.shown}.")
        if in_way(best.name):
            who = ", ".join(m.name for m in members if m.element in in_way(best.name))
            cons.append(
                f"{who} ({', '.join(sorted(in_way(best.name)))}) uses up the elements "
                f"{best.shown} needs."
            )
        elif len(options) > 1 and not helps(best, options[1][1]):
            rival = options[1][1]
            shared = " and ".join(sorted(best.elements & rival.elements))
            cons.append(
                f"{best.shown} and {rival.shown} compete for the same {shared}: "
                "a team built around one does more."
            )
        if best.carry and options[0][2] and not fed_off_field(best):
            other = " or ".join(sorted(best.elements - {carry.element}))
            cons.append(f"Nobody applies {other} from off the field for {carry.name}.")
    else:
        score -= 4
        cons.append("Few elemental reactions.")

    if options and options[0][1].name in EM_SCALED:
        sharers = [m for m in members if m.em_buffer][:2]
        score += EM_SHARER_POINTS * len(sharers)
        if sharers:
            names = " and ".join(m.name for m in sharers)
            verb = "raises" if len(sharers) == 1 else "raise"
            pros.append(
                f"{names} {verb} the party's Elemental Mastery, which {options[0][1].shown} "
                "runs on."
            )

    for element, n in counts.items():
        if n >= 2 and element in RESONANCE:
            # Lunar/Stellar headline: ATK and DMG% resonances count half.
            half = special and element in ("Pyro", "Geo")
            score += RESONANCE_POINTS[element] / (2 if half else 1)
            pros.append(f"{element} resonance: {RESONANCE[element]}.")

    for m in members:
        for reaction in m.team.get("wants_reactions", []):
            if reaction in active:
                score += 5
            else:
                special = SPECIAL_REACTIONS.get(reaction)
                need = special.elements if special else frozenset()
                who = ", ".join(n for n in enablers.get(reaction, []) if n != m.name)[:80]
                score -= 8
                cons.append(
                    f"{m.name} needs {special.shown if special else reaction}: add "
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
