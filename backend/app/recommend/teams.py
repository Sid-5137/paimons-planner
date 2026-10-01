"""Team engine: best teams from the roster, and "what if X joins?".

A rule-based estimate, not a damage simulation. A team's score combines:
- how strong its members are (level and build check),
- whether roles fit (one main damage dealer, sustain),
- elemental reactions and resonances,
- team rules stated in the kits themselves (Moonsign / Ascendant Gleam, Nightsoul,
  Lunar and Stellar reaction enablers, Hexerei) and hand-written rules (data/party_rules.yaml).
Every point comes with a reason the player can read.

Speed: a big roster has millions of possible teams (90 characters: 2.5 million), so the search
never scores them all. Each team gets an upper bound from its members alone (power, support,
and the most each member's rules could add), the search walks teams in a fixed order and
skips every branch whose bound can't reach the scores still in play, and it explains (pros,
cons, label) only the teams it returns. The result is exactly what scoring every team and
sorting would give (tests compare against that).
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache
from itertools import combinations
from math import comb
from threading import Lock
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


class _Facts:
    """What scoring needs from one member, read once: a search scores the same members in
    thousands of teams."""

    __slots__ = (
        "member",
        "name",
        "element",
        "power",
        "boost",
        "carrier",
        "dps",
        "sustain",
        "enables",
        "wants",
        "works",
        "moonsign",
        "gleam",
        "natlan",
        "wants_hexerei",
        "hexerei",
        "rules",
        "most",
        "boost_most",
    )

    def __init__(self, m: Member):
        team = m.team
        self.member = m
        self.name = m.name
        self.element = m.element
        self.power = m.power
        self.boost = m.support / 10 * m.power  # this member's share of the support boost
        self.carrier = m.role in ("dps", "sub_dps")
        self.dps = m.role == "dps"
        self.sustain = m.heals or m.shields or m.role in ("healer", "shielder")
        self.enables = team.get("enables", [])
        self.wants = team.get("wants_reactions", [])
        self.works = team.get("works_with_reactions", [])
        self.moonsign = bool(team.get("moonsign"))
        self.gleam = bool(team.get("ascendant_gleam"))
        self.natlan = bool(team.get("nightsoul"))
        self.wants_hexerei = bool(team.get("wants_hexerei"))
        self.hexerei = bool(team.get("hexerei_member"))
        self.rules = m.rules
        # For the search's upper bound (see _ceiling): this member's power as one of the
        # "others" (24 / 3 per point), plus the most its own kit and rules could ever add:
        # each special reaction it turns on (+6), wants (+5) or works with (+2), Ascendant
        # Gleam (5 + 2 per extra Gleam ≤ 5 each), Nightsoul (3 + n for n ≥ 2 ≤ 2.5 each),
        # Hexerei (+4) and every rule's bonus.
        self.most = 8 * max(0.0, m.power) + (
            6 * len(self.enables)
            + 5 * len(self.wants)
            + 2 * len(self.works)
            + 5 * self.gleam
            + 2.5 * self.natlan
            + 4 * self.wants_hexerei
            + sum(RULE_BONUS.get(r["kind"], 0) for r in m.rules)
        )
        self.boost_most = max(0.0, self.boost)


@lru_cache(maxsize=256)
def _reactions(present: frozenset[str]):
    """(reactions found best first, their points, elements an Anemo member can swirl)."""
    found = sorted(
        {
            REACTIONS[frozenset(p)]
            for p in combinations(sorted(present), 2)
            if frozenset(p) in REACTIONS
        },
        key=lambda r: -r[1],
    )
    points = found[0][1] + (found[1][1] / 3 if len(found) > 1 else 0) if found else None
    swirl = sorted((present - {"Anemo"}) & SWIRLABLE) if "Anemo" in present else []
    return found, points, swirl


class _Notes:
    """Collects a team's explanation while it's scored."""

    __slots__ = ("pros", "cons", "label")

    def __init__(self) -> None:
        self.pros: list[str] = []
        self.cons: list[str] = []
        self.label = ""


def _facts(members, known: dict[int, _Facts] | None = None) -> list[_Facts]:
    """Facts per member; the same Member object always gets the same _Facts object, so
    scoring's "is this the carry?" checks behave exactly as on the members themselves."""
    known = {} if known is None else known
    out = []
    for m in members:
        f = known.get(id(m))
        if f is None:
            f = known[id(m)] = _Facts(m)
        out.append(f)
    return out


def score_team(members: tuple[Member, ...], enablers: dict[str, list[str]]) -> TeamResult:
    notes = _Notes()
    score = _score(tuple(_facts(members)), enablers, notes)
    return TeamResult(
        members=tuple(m.name for m in members),
        score=score,
        label=notes.label,
        pros=_dedupe(notes.pros),
        cons=_dedupe(notes.cons),
    )


def _score(
    fs: tuple[_Facts, ...],
    enablers: dict[str, list[str]] | None = None,
    notes: _Notes | None = None,
) -> int:
    """A team's score (0-100), with the reasons written into `notes` when given. The search
    scores thousands of teams without notes; the arithmetic is the same either way."""
    pros = notes.pros if notes is not None else None
    cons = notes.cons if notes is not None else None

    # Strength: every member's investment counts; the main damage dealer counts most.
    carry = None
    for f in fs:
        if f.carrier and (carry is None or f.power > carry.power):
            carry = f
    has_carrier = carry is not None
    if carry is None:
        for f in fs:
            if carry is None or f.power > carry.power:
                carry = f
    score = 34 * carry.power * (1.0 if has_carrier else 0.6)
    others = [f for f in fs if f is not carry]
    score += 24 * sum([f.power for f in others]) / len(others)

    # Supports that multiply the carry's damage or keep the team safe.
    boost = sum([f.boost for f in others]) * 14
    score += min(boost, 26)
    if notes is not None:
        best = max((f.member for f in others), key=lambda m: m.support * m.power)
        if best.support >= 7 and best.power >= 0.5:
            pros.append(f"{best.name} gives the team a big boost.")
        for f in fs:
            m = f.member
            if m.owned and 0 < m.level < 40:
                cons.append(f"{m.name} is only level {m.level}.")
            elif m.owned and m.level and m.power < UNDERBUILT:
                cons.append(f"{m.name} needs more investment (weapon, talents or artifacts).")

    on_field = [f for f in fs if f.dps]
    if len(on_field) >= 2:
        score -= 7 * (len(on_field) - 1)
        if cons is not None:
            cons.append(f"{on_field[0].name} and {on_field[1].name} both want to be on the field.")

    sustain = next((f for f in fs if f.sustain), None)
    if sustain is not None:
        score += 8
        if pros is not None:
            pros.append(f"{sustain.name} keeps the team alive.")
    else:
        score -= 6
        if cons is not None:
            cons.append("No healer or shield.")

    counts: dict[str, int] = {}
    for f in fs:
        counts[f.element] = counts.get(f.element, 0) + 1
    present = frozenset(counts)
    if notes is not None:
        notes.label = "Mono " + fs[0].element if len(present) == 1 else "Mixed"
    found, points, swirl_targets = _reactions(present)
    if found:
        score += points
        if notes is not None:
            notes.label = found[0][0]
            pros.append(f"{found[0][0]} reactions.")
    if swirl_targets:
        score += 4
        if pros is not None:
            pros.append(f"Swirl spreads {', '.join(swirl_targets)}.")
    if not found and not swirl_targets:
        score -= 4
        if cons is not None:
            cons.append("Few elemental reactions.")

    for element, n in counts.items():
        if n >= 2 and element in RESONANCE:
            score += RESONANCE_POINTS[element]
            if pros is not None:
                pros.append(f"{element} resonance: {RESONANCE[element]}.")

    # Special reactions a teammate turns on (Lunar in Nod-Krai, Stellar in Snezhnaya).
    active: dict[str, list[str]] = {}
    for f in fs:
        for reaction in f.enables:
            if SPECIAL_REACTION_ELEMENTS.get(reaction, frozenset()) <= present:
                active.setdefault(reaction, []).append(f.name)
    for reaction, names in active.items():
        score += 6
        if notes is not None:
            notes.label = reaction
            pros.append(f"{reaction} is on ({' and '.join(names)}).")
    for f in fs:
        for reaction in f.wants:
            if reaction in active:
                score += 5
            else:
                score -= 8
                if cons is not None:
                    need = SPECIAL_REACTION_ELEMENTS.get(reaction, frozenset())
                    who = ", ".join(n for n in enablers.get(reaction, []) if n != f.name)[:80]
                    cons.append(
                        f"{f.name} needs {reaction}: add "
                        f"{who or 'an enabler'} and {' + '.join(sorted(need))}."
                    )
        for reaction in f.works:
            if reaction in active:
                score += 2

    # Moonsign (Nod-Krai): each Moonsign character raises the level; Ascendant Gleam needs 2.
    gleam = [f for f in fs if f.gleam]
    if gleam:
        moonsign = sum(1 for f in fs if f.moonsign)
        if moonsign >= 2:
            score += 5 + 2 * (len(gleam) - 1)
            if pros is not None:
                pros.append(
                    f"Ascendant Gleam: {moonsign} Moonsign characters power up Nod-Krai kits."
                )
        else:
            score -= 8 * len(gleam)
            if cons is not None:
                names = ", ".join(f.name for f in gleam)
                cons.append(
                    f"{names} need a second Moonsign (Nod-Krai) character for Ascendant Gleam."
                )

    # Nightsoul (Natlan): more Natlan characters, more Nightsoul Bursts.
    natlan = [f for f in fs if f.natlan]
    if len(natlan) >= 2:
        score += 3 + len(natlan)
        if pros is not None:
            pros.append(f"{len(natlan)} Natlan characters trigger Nightsoul Bursts more often.")
    elif len(natlan) == 1 and natlan[0] is carry:
        score -= 3
        if cons is not None:
            cons.append(f"{natlan[0].name} is stronger with another Natlan character.")

    # Hexerei
    if any(f.wants_hexerei for f in fs) and sum(1 for f in fs if f.hexerei) >= 2:
        score += 4
        if pros is not None:
            pros.append("A Hexerei teammate upgrades Nicole's buff instantly.")

    team = None
    for f in fs:
        for rule in f.rules:
            if team is None:
                team = tuple(x.member for x in fs)
            ok = _rule_met(rule, f.member, team, counts)
            reason = rule.get("reason")
            kind = rule["kind"]
            if ok:
                # Basic needs (something to swirl, a healer) are expected, not a bonus.
                score += RULE_BONUS.get(kind, 0)
                if pros is not None and reason and kind in _EXPLAINED_RULES:
                    pros.append(reason)
            else:
                score -= (
                    6 if kind in ("needs_swirl_partner", "only_elements", "needs_healer") else 3
                )
                if cons is not None:
                    if kind == "needs_swirl_partner":
                        cons.append(
                            f"{f.name} has nothing to swirl (no Pyro, Hydro, Electro or Cryo)."
                        )
                    elif reason:
                        cons.append(reason)

    return int(max(0, min(100, round(score))))


_EXPLAINED_RULES = ("only_elements", "element_count", "any")


def _rule_met(rule: dict[str, Any], me: Member, members, counts: dict[str, int]) -> bool:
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


# --- Search -------------------------------------------------------------------------------

# A bound must reach (score - 0.5) for the team to round to `score`; the rest is headroom
# for floating-point noise between the bound and the exact score.
_ROUNDING = 0.5 + 1e-6
SMALL_SEARCH = 500  # several teams wanted from this many or fewer: score them all
PREFIX = 10  # members used to guess the k-th team's score (fewer guess too low, more cost more)
TOP_SCORE = 100
_ELEMENTS = tuple(RESONANCE)


@cache
def _elements_most(elements: tuple[str, ...], left: int) -> float:
    """The most a team's elements can be worth (reactions, swirl or the "few reactions"
    penalty, resonances) when it already has `elements` and `left` members still to come.
    Another member never makes this smaller, so the best of the 7 elements per open slot
    covers any element at all."""
    if left > 0:
        return max(
            _elements_most(tuple(sorted((*elements, e), key=str)), left - 1) for e in _ELEMENTS
        )
    counts: dict[str, int] = {}
    for e in elements:
        counts[e] = counts.get(e, 0) + 1
    found, points, swirl = _reactions(frozenset(counts))
    value = (points or 0) + (4 if swirl else 0) - (4 if not found and not swirl else 0)
    return value + sum(RESONANCE_POINTS[e] for e, n in counts.items() if n >= 2 and e in RESONANCE)


def _ceiling(top_power: float, most: float, boost: float, elements: float, sustain: bool) -> float:
    """The highest a team's unrounded score could be, from its strongest member's power, its
    members' summed `most` and boost shares, the most its elements can be worth, and whether
    it can have a healer or shield.

    The carry counts 34 and the three others 24 / 3 each, so strength ≤ 26 × top power +
    8 × every member's power (which `most` holds); the support boost is capped at 26 and
    can't exceed all four members' shares × 14; each member's own kit and rules add at most
    the rest of its `most`. Penalties (two on-field carries, unmet needs) only lower it."""
    return (
        (8 if sustain else -6) + elements + 26 * top_power + most + min(14 * boost, 26) + _ROUNDING
    )


class _Stop(Exception):
    """The search found everything it needs."""


class _Search:
    """Teams of `must` + `need` members of `pool`, scored on demand in the order the old
    exhaustive search listed them (`itertools.combinations` order), skipping teams that
    can't reach `floor`. With `bounded=False`, `_varied` scores every team."""

    def __init__(
        self, pool: list[_Facts], must: tuple[_Facts, ...], need: int, bounded: bool = True
    ):
        self.pool = pool
        self.must = must
        self.need = need
        self.bounded = bounded
        self.power = [f.power for f in pool]
        n = len(pool)
        # best_most[r][s] / best_boost[r][s]: the largest sum of r members' `most` / boost
        # among pool[s:]; sustain_after[s]: someone in pool[s:] heals or shields.
        self.best_most = [[0.0] * (n + 1) for _ in range(need + 1)]
        self.best_boost = [[0.0] * (n + 1) for _ in range(need + 1)]
        self.sustain_after = [False] * (n + 1)
        top_most: list[float] = []
        top_boost: list[float] = []
        for s in range(n - 1, -1, -1):
            top_most = sorted([*top_most, pool[s].most], reverse=True)[:need]
            top_boost = sorted([*top_boost, pool[s].boost_most], reverse=True)[:need]
            for r in range(1, need + 1):
                self.best_most[r][s] = sum(top_most[:r])
                self.best_boost[r][s] = sum(top_boost[:r])
            self.sustain_after[s] = pool[s].sustain or self.sustain_after[s + 1]
        self.floor = 0
        self.scored = 0

    def run(self, found) -> None:
        """Call `found(indices, score)` for every team that may score ≥ `floor`, in order.
        `found` may raise `floor` as it goes, or raise _Stop to end the search."""
        must = self.must
        try:
            if self.need == 0:
                self.scored += 1
                found((), _score(must))
                return
            self._walk(
                0,
                self.need,
                (),
                (),
                max(0.0, max((f.power for f in must), default=0.0)),
                sum(f.most for f in must),
                sum(f.boost_most for f in must),
                tuple(sorted((f.element for f in must), key=str)),
                any(f.sustain for f in must),
                found,
            )
        except _Stop:
            pass

    def _walk(self, start, left, chosen, facts, top, most, boost, elems, sustain, found):
        pool, power = self.pool, self.power
        best_most, best_boost, sustain_after = self.best_most, self.best_boost, self.sustain_after
        open_slots = _elements_most(elems, left)
        for i in range(start, len(pool) - left + 1):
            # The pool is strongest first, so this bounds every team that takes pool[i] or
            # anyone after it here: once it fails, nothing later in this loop can do better.
            p = power[i] if power[i] > top else top
            if (
                _ceiling(
                    p,
                    most + best_most[left][i],
                    boost + best_boost[left][i],
                    open_slots,
                    sustain or sustain_after[i],
                )
                < self.floor
            ):
                return
            f = pool[i]
            most2, boost2 = most + f.most, boost + f.boost_most
            elems2 = tuple(sorted((*elems, f.element), key=str))
            sustain2 = sustain or f.sustain
            if left == 1:
                if _ceiling(p, most2, boost2, _elements_most(elems2, 0), sustain2) < self.floor:
                    continue
                self.scored += 1
                found((*chosen, i), _score((*self.must, *facts, f)))
                continue
            q = power[i + 1] if power[i + 1] > p else p
            if (
                _ceiling(
                    q,
                    most2 + best_most[left - 1][i + 1],
                    boost2 + best_boost[left - 1][i + 1],
                    _elements_most(elems2, left - 1),
                    sustain2 or sustain_after[i + 1],
                )
                < self.floor
            ):
                continue
            self._walk(
                i + 1,
                left - 1,
                (*chosen, i),
                (*facts, f),
                p,
                most2,
                boost2,
                elems2,
                sustain2,
                found,
            )


def _varied(search: _Search, k: int) -> list[tuple[int, ...]]:
    """The teams the old search returned: all teams sorted by score (ties in listing order),
    then greedily the next team sharing at most 2 members with each one already picked,
    until `k` (at least one, as before). Returns pool indices per team."""
    names = [f.name for f in search.pool]
    must_names = {f.name for f in search.must}
    picked: list[tuple[int, ...]] = []
    picked_sets: list[set[str]] = []
    goal = max(1, k)

    def offer(team: tuple[int, ...]) -> bool:
        members = must_names | {names[i] for i in team}
        if all(len(members & p) <= 2 for p in picked_sets):
            picked.append(team)
            picked_sets.append(members)
        return len(picked) >= goal

    if not search.bounded or (goal > 1 and comb(len(search.pool), search.need) <= SMALL_SEARCH):
        everything: list[tuple[int, int, tuple[int, ...]]] = []
        search.run(lambda team, s: everything.append((-s, len(everything), team)))
        for _, _, team in sorted(everything):
            if offer(team):
                break
        return picked

    if goal == 1:
        # The single best team: the first in listing order with the top score. A later
        # team must beat the best so far outright, so the floor rises as better ones appear.
        best: list = []

        def better(team: tuple[int, ...], s: int) -> None:
            if not best or s > best[1]:
                best[:] = [team, s]
                search.floor = s + 1
                if s >= TOP_SCORE:
                    raise _Stop

        search.run(better)
        return [best[0]] if best else []

    # Several varied teams. Guess the score the last pick will have from the strongest few
    # members, then collect every team that may reach it and pick from those, best first.
    # Teams at the best score not yet handled arrive in final order, so they're offered at
    # once (often that's all it takes). If that doesn't give `k` teams, lower the floor and
    # go on below the old one.
    floor, ceiling = _guess_floor(search, goal), TOP_SCORE + 1
    while True:
        search.floor = floor
        levels: dict[int, list[tuple[int, ...]]] = {}
        done: list[bool] = []

        def collect(team, s, levels=levels, floor=floor, ceiling=ceiling, done=done) -> None:
            if s == ceiling - 1:
                if offer(team):
                    done.append(True)
                    raise _Stop
            elif floor <= s < ceiling:
                levels.setdefault(s, []).append(team)

        search.run(collect)
        if done:
            return picked
        for s in range(ceiling - 2, floor - 1, -1):
            for team in levels.get(s, ()):
                if offer(team):
                    return picked
        if floor <= 0:
            return picked
        ceiling, floor = floor, max(0, floor - max(4, (TOP_SCORE + 1 - floor) // 2))


def _guess_floor(search: _Search, goal: int) -> int:
    """The score of the `goal`-th varied team among the strongest PREFIX members: a fair
    first guess of where the real `goal`-th team lands (a wrong guess only costs time)."""
    small = _Search(search.pool[:PREFIX], search.must, search.need, bounded=False)
    teams = _varied(small, goal)
    if len(teams) < goal:
        return 0
    return min(_score((*small.must, *(small.pool[i] for i in t))) for t in teams)


# Results of recent searches. A team's score depends only on its members, so the key holds
# everything about them that scoring reads: a new roster sync or game-data update misses.
_MEMO: OrderedDict = OrderedDict()
_MEMO_LOCK = Lock()
MEMO_SIZE = 256


def _member_key(m: Member):
    return (m, repr(m.team), repr(m.rules))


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
    key = (
        tuple(_member_key(m) for m in pool),
        tuple(_member_key(m) for m in must),
        tuple((r, tuple(v)) for r, v in enablers.items()),
    )
    with _MEMO_LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
    # Picks are made one at a time, so the first k of a longer answer are the answer for k.
    if hit is None or (hit[0] < k and len(hit[1]) >= hit[0]):
        known: dict[int, _Facts] = {}
        pool_facts, must_facts = _facts(pool, known), tuple(_facts(must, known))
        # The bound assumes four different members; a member passed twice is scored as-is.
        distinct = len(known) == len(pool) + len(must)
        teams = _varied(_Search(pool_facts, must_facts, need, bounded=distinct), k)
        results = [score_team((*must, *(pool[i] for i in t)), enablers) for t in teams]
        hit = (max(1, k), results)
        with _MEMO_LOCK:
            _MEMO[key] = hit
            while len(_MEMO) > MEMO_SIZE:
                _MEMO.popitem(last=False)
    return [replace(r, pros=list(r.pros), cons=list(r.cons)) for r in hit[1][: max(1, k)]]


_SCORES: OrderedDict = OrderedDict()
SCORES_SIZE = 16


def team_scores(pool: list[Member]) -> list[int]:
    """Every 4-member team of `pool` scored, in `itertools.combinations` order (the same
    numbers `score_team` gives, without the explanations). Recent pools are kept."""
    key = tuple(_member_key(m) for m in pool)
    with _MEMO_LOCK:
        hit = _SCORES.get(key)
        if hit is not None:
            _SCORES.move_to_end(key)
            return hit
    facts = _facts(pool)
    scores = [_score(team) for team in combinations(facts, 4)]
    with _MEMO_LOCK:
        _SCORES[key] = scores
        while len(_SCORES) > SCORES_SIZE:
            _SCORES.popitem(last=False)
    return scores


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
