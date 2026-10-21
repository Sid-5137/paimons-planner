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
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache
from itertools import combinations
from math import comb
from threading import Lock
from typing import Any

SWIRLABLE = frozenset({"Pyro", "Hydro", "Electro", "Cryo"})  # also what Geo crystallizes


@dataclass(frozen=True)
class Reaction:
    """A reaction the engine weighs. Weights (0-10) are ours, from the damage maths in
    docs/research/reactions.md (damage per trigger, whether it can crit, trigger limits,
    the buffs built around it), not copied from any tier list."""

    name: str
    elements: frozenset[str]
    weight: float
    carry: frozenset[str] = frozenset()  # full value only if the main damage dealer is one
    converter: bool = False  # needs a teammate whose kit turns it on (Lunar, Stellar)
    replaces: frozenset[str] = frozenset()  # base reactions it takes the place of
    contributors: bool = False  # several characters' hits add up (top 1, then ½, then 1/12)
    title: str = ""

    @property
    def shown(self) -> str:
        return self.title or self.name


def _reaction(name, elements, weight, carry=(), replaces=(), **kw) -> Reaction:
    return Reaction(
        name, frozenset(elements), weight, frozenset(carry), replaces=frozenset(replaces), **kw
    )


# Best first, so ties keep this order. Swirl and Crystallize also need a Pyro, Hydro,
# Electro or Cryo teammate. Amplifying and additive reactions multiply the trigger's own
# hit, so they're worth less when the main damage dealer isn't the one triggering them.
BASE_REACTIONS = (
    _reaction("Vaporize", ("Pyro", "Hydro"), 7, carry=("Pyro", "Hydro")),
    _reaction("Melt", ("Pyro", "Cryo"), 7, carry=("Pyro", "Cryo")),
    _reaction("Hyperbloom", ("Dendro", "Hydro", "Electro"), 7),
    _reaction("Spread", ("Dendro", "Electro"), 6.5, carry=("Dendro",)),
    _reaction("Aggravate", ("Dendro", "Electro"), 6, carry=("Electro",)),
    _reaction("Freeze", ("Hydro", "Cryo"), 5, carry=("Cryo", "Hydro")),
    _reaction("Bloom", ("Hydro", "Dendro"), 5),
    _reaction("Swirl", ("Anemo",), 5),
    _reaction("Overloaded", ("Pyro", "Electro"), 4.5),
    _reaction("Electro-Charged", ("Electro", "Hydro"), 4),
    _reaction("Burgeon", ("Dendro", "Hydro", "Pyro"), 4),
    _reaction("Superconduct", ("Cryo", "Electro"), 3),
    _reaction("Burning", ("Pyro", "Dendro"), 3),
    _reaction("Crystallize", ("Geo",), 2),
)
# Turned on by a converter in the party (kit facts: items.yaml → kit.team.enables). They
# can crit, ignore DEF and have whole artifact sets and constellations built on them.
SPECIAL_REACTIONS = {
    r.name: r
    for r in (
        _reaction(
            "Lunar-Charged",
            ("Electro", "Hydro"),
            9,
            converter=True,
            replaces=("Electro-Charged",),
            contributors=True,
        ),
        _reaction(
            "Stellar-Conduct",
            ("Cryo", "Electro"),
            9,
            converter=True,
            replaces=("Superconduct",),
        ),
        _reaction(
            "Stellar-Swirl",
            ("Anemo", "Cryo"),
            8.5,
            converter=True,
            contributors=True,
            title="Stellar Swirl",
        ),
        _reaction(
            "Lunar-Bloom",
            ("Hydro", "Dendro"),
            7,
            converter=True,
            replaces=("Bloom", "Hyperbloom", "Burgeon"),
        ),
        _reaction("Lunar-Crystallize", ("Geo", "Hydro"), 7, converter=True),
    )
}
SPECIAL_REACTION_ELEMENTS = {name: r.elements for name, r in SPECIAL_REACTIONS.items()}
# Elements that pull a reaction's aura into a different reaction (elemental gauge theory;
# docs/research/reactions.md): Pyro melts away the Cryo that Stellar Swirl swirls, Hydro
# blooms the Dendro that Spread needs. Stellar-Conduct and Stellar Swirl compete for the same
# Cryo (Electro takes it for one, Anemo for the other), so each gets in the other's way. Not
# interference: Hydro for Stellar Swirl (frozen enemies still swirl Cryo), Electro for Bloom
# (Hyperbloom is its own reaction).
INTERFERES: dict[str, frozenset[str]] = {
    name: frozenset(elements)
    for name, elements in {
        "Vaporize": ("Cryo", "Electro", "Dendro"),
        "Melt": ("Hydro", "Electro", "Dendro"),
        "Freeze": ("Pyro", "Electro", "Dendro"),
        "Hyperbloom": ("Pyro", "Cryo"),
        "Bloom": ("Pyro", "Cryo"),
        "Spread": ("Hydro", "Pyro", "Cryo"),
        "Aggravate": ("Hydro", "Pyro", "Cryo"),
        "Overloaded": ("Hydro", "Cryo", "Dendro"),
        "Electro-Charged": ("Pyro", "Cryo", "Dendro"),
        "Burgeon": ("Cryo", "Electro"),
        "Superconduct": ("Pyro", "Hydro"),
        "Burning": ("Hydro", "Cryo", "Electro"),
        "Lunar-Charged": ("Pyro", "Cryo", "Dendro"),
        "Stellar-Conduct": ("Pyro", "Hydro", "Anemo"),
        "Stellar-Swirl": ("Pyro", "Electro"),
        "Lunar-Bloom": ("Pyro", "Cryo"),
        "Lunar-Crystallize": ("Pyro", "Cryo", "Electro", "Dendro"),
    }.items()
}
INTERFERENCE = 0.15  # a reaction's worth lost per element that gets in its way
INTERFERENCE_FLOOR = 0.55
# The main damage dealer is on the field most of the time: when their own element gets in
# the way (Diluc's Pyro in a Stellar-Conduct team), the reaction barely happens.
CARRY_INTERFERES = 0.6
NO_OFF_FIELD_SOURCE = 0.85  # carry-triggered reaction with nobody applying the other element
HIGH_BURST = 80  # Energy; such a burst needs a battery or a same-element teammate
# Reactions whose damage runs on Elemental Mastery alone (Lunar, Stellar and transformative
# ones): a teammate who raises the party's EM (Sucrose, Nahida) is worth more there.
EM_SCALED = frozenset(
    {
        "Lunar-Charged",
        "Lunar-Bloom",
        "Lunar-Crystallize",
        "Stellar-Conduct",
        "Stellar-Swirl",
        "Hyperbloom",
        "Bloom",
        "Burgeon",
        "Burning",
        "Overloaded",
        "Electro-Charged",
        "Superconduct",
        "Swirl",
    }
)
EM_SHARER_POINTS = 2.5
EM_SHARERS_COUNTED = 2
SLOW_BURST_PENALTY = 3
POINTS_PER_WEIGHT = 1.6  # weight 10 ≈ 16 of a team's 100 points
SECOND_SHARE = 0.25  # a second reaction that helps the headline adds a quarter of its worth
# Second reactions that help the headline instead of competing for its element: Swirl and
# Crystallize spread elements or shield, and the Quicken family (Spread, Aggravate,
# Hyperbloom) feeds itself. Any other reaction that shares an element with the headline
# splits that element with it, so it adds nothing: a team does more built around one reaction.
SUPPORT_REACTIONS = frozenset({"Swirl", "Crystallize"})
QUICKEN_FAMILY = frozenset({"Hyperbloom", "Spread", "Aggravate"})
# Frozen enemies keep their Cryo, and Anemo swirls it all the same.
HELPING_PAIRS = frozenset({frozenset({"Stellar-Swirl", "Freeze"})})
OFF_CARRY = 0.65  # an amplifying/additive reaction the main damage dealer doesn't trigger
SPECIAL_OFF_CARRY = 0.8  # a Lunar/Stellar reaction that doesn't feed the main damage dealer
CONTRIBUTORS_BONUS = 0.5  # 3+ characters adding to a reaction whose hits combine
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
# Lunar and Stellar damage ignores DMG% bonuses and runs on Elemental Mastery, so when one
# is a team's headline reaction, ATK and DMG% resonances count half (docs/research/reactions.md).
SPECIAL_HALF_RESONANCE = frozenset({"Pyro", "Geo"})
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
    also: tuple[str, ...] = ()  # other roles the character can play (recommend/roles.py)
    burst_cost: int = 0  # Energy (0 when unknown)
    battery: bool = False  # gives teammates Energy
    off_field: bool = False  # applies their element from off the field (a Sub-DPS or tagged)
    em_buffer: bool = False  # raises teammates' Elemental Mastery
    tags: tuple[str, ...] = ()  # healer, shielder, buffer, battery... (recommend/roles.py)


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
        "can_dps",
        "burst_cost",
        "battery",
        "off_field",
        "em_buffer",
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
        self.can_dps = self.dps or "dps" in m.also
        self.burst_cost = m.burst_cost
        self.battery = m.battery
        self.off_field = m.off_field or m.role == "sub_dps"
        self.em_buffer = m.em_buffer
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
        # each special reaction it turns on (its full points), wants (+5) or works with
        # (+2), Ascendant Gleam (5 + 2 per extra Gleam ≤ 5 each), Nightsoul (3 + n for n ≥ 2
        # ≤ 2.5 each), Hexerei (+4) and every rule's bonus.
        self.most = 8 * max(0.0, m.power) + (
            sum(_special_most(r) for r in self.enables)
            + 5 * len(self.wants)
            + 2 * len(self.works)
            + 5 * self.gleam
            + 2.5 * self.natlan
            + 4 * self.wants_hexerei
            + EM_SHARER_POINTS * self.em_buffer
            + sum(RULE_BONUS.get(r["kind"], 0) for r in m.rules)
        )
        self.boost_most = max(0.0, self.boost)


def _special_most(name: str) -> float:
    r = SPECIAL_REACTIONS.get(name)
    return POINTS_PER_WEIGHT * (r.weight + CONTRIBUTORS_BONUS * r.contributors) if r else 0.0


@lru_cache(maxsize=256)
def _base_reactions(present: frozenset[str]) -> tuple[Reaction, ...]:
    """The reactions these elements make on their own, best first."""
    return tuple(
        r
        for r in BASE_REACTIONS
        if r.elements <= present and (r.name not in ("Swirl", "Crystallize") or present & SWIRLABLE)
    )


def _carry(fs: tuple[_Facts, ...]) -> tuple[_Facts, bool]:
    """The main damage dealer: the strongest Main DPS, else the strongest member who can
    also play Main DPS (Mizuki), else the strongest Sub-DPS, else the strongest member; and
    whether the team has a damage dealer at all."""
    carry = None
    for test in (lambda f: f.dps, lambda f: f.can_dps, lambda f: f.carrier):
        for f in fs:
            if test(f) and (carry is None or f.power > carry.power):
                carry = f
        if carry is not None:
            return carry, True
    for f in fs:
        if carry is None or f.power > carry.power:
            carry = f
    return carry, False


def _elements(fs: tuple[_Facts, ...]):
    """(element counts, elements present, special reactions on → who turns them on)."""
    counts: dict[str, int] = {}
    for f in fs:
        counts[f.element] = counts.get(f.element, 0) + 1
    present = frozenset(counts)
    active: dict[str, list[str]] = {}
    for f in fs:
        for name in f.enables:
            r = SPECIAL_REACTIONS.get(name)
            if r is not None and r.elements <= present:
                active.setdefault(name, []).append(f.name)
    return counts, present, active


def _interference(name: str, present: frozenset[str], carry: _Facts) -> float:
    in_way = INTERFERES.get(name, frozenset())
    n = len(in_way & present)
    if not n:
        return 1.0
    factor = max(INTERFERENCE_FLOOR, 1 - INTERFERENCE * n)
    return factor * CARRY_INTERFERES if carry.element in in_way else factor


def _off_field_source(fs: tuple[_Facts, ...], r: Reaction, carry: _Facts) -> bool:
    """Someone other than the main damage dealer applies the reaction's other element from
    off the field (Xingqiu's Hydro for a Pyro carry's Vaporize)."""
    other = r.elements - {carry.element}
    return not other or any(f is not carry and f.off_field and f.element in other for f in fs)


def _reaction_values(
    fs: tuple[_Facts, ...],
    present: frozenset[str],
    counts: dict[str, int],
    carry: _Facts,
    active: dict[str, list[str]],
) -> list[tuple[float, Reaction, bool]]:
    """Every reaction the team makes as (worth, reaction, feeds the main damage dealer),
    the team's headline reaction first. Elements that get in a reaction's way lower its
    worth, and so does a carry-triggered reaction nobody feeds from off the field."""
    replaced: set[str] = set()
    for name in active:
        replaced |= SPECIAL_REACTIONS[name].replaces
    others_swirl = present & SWIRLABLE - {"Cryo"}
    stellar_swirl = "Stellar-Swirl" in active
    values: list[tuple[float, Reaction, bool]] = []
    for name in active:
        r = SPECIAL_REACTIONS[name]
        feeds = (
            carry.element in r.elements
            or name in carry.enables
            or name in carry.wants
            or name in carry.works
        )
        w = r.weight * (1.0 if feeds else SPECIAL_OFF_CARRY)
        if r.contributors and sum(counts.get(e, 0) for e in r.elements) >= 3:
            w += CONTRIBUTORS_BONUS
        values.append((w * _interference(name, present, carry), r, feeds))
    for r in _base_reactions(present):
        if r.name in replaced or (r.name == "Swirl" and stellar_swirl and not others_swirl):
            continue
        feeds = not r.carry or carry.element in r.carry
        w = r.weight * (1.0 if feeds else OFF_CARRY) * _interference(r.name, present, carry)
        if r.carry and feeds and not _off_field_source(fs, r, carry):
            w *= NO_OFF_FIELD_SOURCE
        values.append((w, r, feeds))
    # Swirl's worth is support (spreading, shred): never a team's headline reaction when
    # there's another one. Stable sort: equal values keep their order.
    values.sort(key=lambda v: (v[1].name == "Swirl", -v[0]))
    return values


def main_damage_dealer(members: tuple[Member, ...]) -> str:
    """Who the team's main damage dealer is (see _carry)."""
    return _carry(tuple(_facts(members)))[0].name


def main_reaction(fs: tuple[_Facts, ...]) -> str | None:
    """The team's headline reaction as shown (its label when it has one), cheaply."""
    counts, present, active = _elements(fs)
    values = _reaction_values(fs, present, counts, _carry(fs)[0], active)
    return values[0][1].shown if values else None


def _complements(head: Reaction, other: Reaction) -> bool:
    """Whether a second reaction helps the headline rather than splitting its element."""
    if head.name in SUPPORT_REACTIONS or other.name in SUPPORT_REACTIONS:
        return True
    if head.name in QUICKEN_FAMILY and other.name in QUICKEN_FAMILY:
        return True
    if frozenset({head.name, other.name}) in HELPING_PAIRS:
        return True
    return not head.elements & other.elements


def _reaction_points(
    fs: tuple[_Facts, ...],
    present: frozenset[str],
    counts: dict[str, int],
    carry: _Facts,
    active: dict[str, list[str]],
    notes: _Notes | None,
) -> tuple[float, Reaction | None]:
    """The team's reactions: the best one in full, plus a quarter of the best other one that
    helps it (see _complements), each scaled by whether it feeds the main damage dealer; and
    the best one (None when there's none)."""
    values = _reaction_values(fs, present, counts, carry, active)
    stellar_swirl = "Stellar-Swirl" in active
    if not values:
        if notes is not None:
            notes.cons.append("Few elemental reactions.")
        return -4, None
    head = values[0]
    second = next((v for v in values[1:] if _complements(head[1], v[1])), None)
    points = head[0] + (SECOND_SHARE * second[0] if second else 0)
    if notes is not None:
        notes.label = head[1].shown
        for _, r, _ in (head, second) if second else (head,):
            if r.converter:
                notes.pros.append(f"{r.shown} is on ({' and '.join(active[r.name])}).")
            elif r.name == "Swirl":
                targets = sorted(present & SWIRLABLE - ({"Cryo"} if stellar_swirl else set()))
                notes.pros.append(f"Swirl spreads {', '.join(targets)}.")
            else:
                notes.pros.append(f"{r.shown} reactions.")
        _, best, feeds = values[0]
        if not feeds:
            notes.cons.append(
                f"{carry.name} (the main damage dealer) doesn't take part in {best.shown}."
            )
        in_way = INTERFERES.get(best.name, frozenset()) & present
        if in_way:
            who = ", ".join(f.name for f in fs if f.element in in_way)
            notes.cons.append(
                f"{who} ({', '.join(sorted(in_way))}) uses up the elements {best.shown} needs."
            )
        elif len(values) > 1 and not _complements(best, values[1][1]):
            rival = values[1][1]
            shared = " and ".join(sorted(best.elements & rival.elements))
            notes.cons.append(
                f"{best.shown} and {rival.shown} compete for the same {shared}: "
                "a team built around one does more."
            )
        if best.carry and feeds and not _off_field_source(fs, best, carry):
            other = " or ".join(sorted(best.elements - {carry.element}))
            notes.cons.append(f"Nobody applies {other} from off the field for {carry.name}.")
    return POINTS_PER_WEIGHT * points, values[0][1]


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
    carry, has_carrier = _carry(fs)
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

    # Big bursts need Energy: a battery, or teammates of the same element.
    for f in fs:
        if (
            f.burst_cost >= HIGH_BURST
            and not f.battery
            and not any(o is not f and (o.battery or o.element == f.element) for o in fs)
        ):
            score -= SLOW_BURST_PENALTY
            if cons is not None:
                cons.append(
                    f"{f.name}'s burst costs {f.burst_cost} Energy, with no battery or "
                    f"{f.element} teammate to charge it."
                )

    # Reactions, including special ones a teammate turns on (Lunar, Stellar).
    counts, present, active = _elements(fs)
    if notes is not None:
        notes.label = "Mono " + fs[0].element if len(present) == 1 else "Mixed"
    points, headline = _reaction_points(fs, present, counts, carry, active, notes)
    score += points
    special = headline is not None and headline.converter

    if headline is not None and headline.name in EM_SCALED:
        sharers = [f for f in fs if f.em_buffer][:EM_SHARERS_COUNTED]
        score += EM_SHARER_POINTS * len(sharers)
        if pros is not None and sharers:
            names = " and ".join(f.name for f in sharers)
            verb = "raises" if len(sharers) == 1 else "raise"
            pros.append(
                f"{names} {verb} the party's Elemental Mastery, which {headline.shown} runs on."
            )

    for element, n in counts.items():
        if n >= 2 and element in RESONANCE:
            half = special and element in SPECIAL_HALF_RESONANCE
            score += RESONANCE_POINTS[element] / (2 if half else 1)
            if pros is not None:
                pros.append(f"{element} resonance: {RESONANCE[element]}.")

    for f in fs:
        for reaction in f.wants:
            if reaction in active:
                score += 5
            else:
                score -= 8
                if cons is not None:
                    special = SPECIAL_REACTIONS.get(reaction)
                    need = special.elements if special else frozenset()
                    shown = special.shown if special else reaction
                    who = ", ".join(n for n in enablers.get(reaction, []) if n != f.name)[:80]
                    cons.append(
                        f"{f.name} needs {shown}: add "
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
    # Every reaction at full value (a special one's worth is in its converter's `most`; a
    # special reaction always has a base one of the same elements, so no penalty case hides).
    weights = [r.weight for r in _base_reactions(frozenset(counts))]
    if weights:
        value = POINTS_PER_WEIGHT * (
            weights[0] + SECOND_SHARE * weights[1] if len(weights) > 1 else weights[0]
        )
    else:
        value = -4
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


# What a team can be asked to have (the "Team from your characters" builder).
ROLE_NEEDS: dict[str, Callable[[Member], bool]] = {
    "healer": lambda m: "healer" in m.tags or m.role == "healer",
    "shielder": lambda m: "shielder" in m.tags or m.role == "shielder",
    "buffer": lambda m: "buffer" in m.tags,
    "battery": lambda m: m.battery or "battery" in m.tags,
}


def best_teams_where(
    pool: list[Member],
    enablers: dict[str, list[str]],
    ok: Callable[[tuple[Member, ...], tuple[_Facts, ...]], bool],
    k: int = 3,
    must: tuple[Member, ...] = (),
) -> list[TeamResult]:
    """The `k` best varied teams (all of `must` plus members of `pool`) that pass `ok`.
    Scores every team, so keep `pool` to about 18 (a few thousand teams); variety as in
    best_teams: each team shares at most 2 members with every team picked before it."""
    fixed = {m.name for m in must}
    pool = [m for m in pool if m.name not in fixed]
    need = 4 - len(must)
    if need < 0 or len(pool) < need:
        return []
    known: dict[int, _Facts] = {}
    pool_facts, must_facts = _facts(pool, known), tuple(_facts(must, known))
    scored: list[tuple[int, int, tuple[Member, ...]]] = []
    for idx in combinations(range(len(pool)), need):
        team = (*must, *(pool[i] for i in idx))
        facts = (*must_facts, *(pool_facts[i] for i in idx))
        if ok(team, facts):
            scored.append((-_score(facts), len(scored), team))
    scored.sort(key=lambda x: (x[0], x[1]))
    picked: list[TeamResult] = []
    picked_sets: list[set[str]] = []
    for _, _, team in scored:
        names = {m.name for m in team}
        if all(len(names & p) <= 2 for p in picked_sets):
            picked.append(score_team(team, enablers))
            picked_sets.append(names)
            if len(picked) >= k:
                break
    return picked


def teams_with_roles(
    members: list[Member],
    enablers: dict[str, list[str]],
    needs: tuple[str, ...],
    k: int = 3,
    must: tuple[Member, ...] = (),
    pool_limit: int = 18,
) -> list[TeamResult]:
    """The best teams that have someone for every role in `needs` (see ROLE_NEEDS)."""
    tests = [ROLE_NEEDS[n] for n in needs]

    def ok(team: tuple[Member, ...], facts) -> bool:
        return all(any(test(m) for m in team) for test in tests)

    # The strongest characters, plus the strongest who fill each needed role, so a role
    # only weaker characters fill can still be met.
    usable = [m for m in members if m.power > 0]
    pool = candidate_pool(usable, pool_limit)
    for test in tests:
        for m in sorted((m for m in usable if test(m)), key=lambda m: -m.power)[:3]:
            if m not in pool:
                pool.append(m)
    return best_teams_where(pool, enablers, ok, k=k, must=must)


def reaction_by_name(name: str) -> Reaction | None:
    return SPECIAL_REACTIONS.get(name) or next((r for r in BASE_REACTIONS if r.name == name), None)


def focused_teams(
    members: list[Member], enablers: dict[str, list[str]], reaction: str, k: int = 2
) -> list[TeamResult]:
    """The best teams built around one reaction: it's their headline, and nobody brings an
    element that competes with it (INTERFERES). The reaction's own elements and its
    converters always make the pool; the strongest of everyone else fill it up."""
    r = reaction_by_name(reaction)
    if r is None:
        return []
    away = INTERFERES.get(reaction, frozenset())
    usable = [m for m in members if m.power > 0 and m.element not in away]
    holders = sorted(
        (m for m in usable if m.element in r.elements or reaction in m.team.get("enables", [])),
        key=lambda m: -m.power,
    )[:10]
    rest = sorted((m for m in usable if m not in holders), key=lambda m: -m.power)
    pool = holders + rest[: 18 - len(holders)]

    def ok(team: tuple[Member, ...], facts) -> bool:
        return main_reaction(facts) == r.shown

    return best_teams_where(pool, enablers, ok, k=k)


def team_jobs(members: tuple[Member, ...], reaction: str) -> dict[str, list[str]]:
    """What each member does in a team built around `reaction`, in plain words."""
    r = reaction_by_name(reaction)
    carry = main_damage_dealer(members)
    out: dict[str, list[str]] = {}
    for m in members:
        jobs = []
        if m.name == carry:
            jobs.append("Main damage dealer")
        if reaction in m.team.get("enables", []):
            jobs.append(f"Turns on {r.shown}" if r else "Converter")
        elif reaction == "Stellar-Swirl" and m.element == "Anemo":
            jobs.append("Swirls the Cryo")
        elif r is not None and m.element in r.elements:
            jobs.append(f"Brings {m.element}")
        if reaction in m.team.get("wants_reactions", []):
            jobs.append(f"Built for {r.shown if r else reaction}")
        if m.em_buffer:
            jobs.append("Shares Elemental Mastery")
        for need, label in (
            ("healer", "Heals"),
            ("shielder", "Shields"),
            ("buffer", "Buffs the team"),
            ("battery", "Gives Energy"),
        ):
            if ROLE_NEEDS[need](m):
                jobs.append(label)
        out[m.name] = jobs or ["Adds strength"]
    return out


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


def best_swaps(
    team: tuple[Member, ...],
    pool: list[Member],
    enablers: dict[str, list[str]],
    exclude: frozenset[str] | set[str] = frozenset(),
    k: int = 3,
) -> list[dict[str, Any]]:
    """The one-character swaps that raise a team's score most, best first: every slot tried
    with every built character in `pool` (except the team and `exclude`, e.g. the other
    Abyss half). At most one suggestion per character swapped out."""
    known: dict[int, _Facts] = {}
    base = _score(tuple(_facts(team, known)))
    inside = {m.name for m in team}
    options = [m for m in pool if m.power > 0 and m.name not in inside and m.name not in exclude]
    best: dict[int, tuple[int, Member]] = {}
    for i in range(len(team)):
        rest = team[:i] + team[i + 1 :]
        for m in options:
            s = _score(tuple(_facts((*rest, m), known)))
            if s > base and (i not in best or s > best[i][0]):
                best[i] = (s, m)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:k]
    out = []
    for i, (s, m) in ranked:
        after = score_team((*team[:i], m, *team[i + 1 :]), enablers)
        out.append({"out": team[i].name, "in": m.name, "delta": s - base, "after": after})
    return out


def best_by_reaction(
    members: list[Member], enablers: dict[str, list[str]], pool_limit: int = 16
) -> list[tuple[Reaction, TeamResult]]:
    """For every reaction your characters can make, the best team whose headline reaction
    it is, strongest first. Swirl and Crystallize are support reactions, not team identities.

    Exact within the pool (the reaction's own elements first, then the strongest of
    everyone else): the bounded search walks teams as `best_teams` does, keeps only teams
    whose headline reaction matches, and raises the bar after each one it keeps."""
    built = [m for m in members if m.power > 0]
    found: list[tuple[Reaction, TeamResult]] = []
    for r in (*SPECIAL_REACTIONS.values(), *BASE_REACTIONS):
        if r.name in ("Swirl", "Crystallize"):
            continue
        holders = sorted((m for m in built if m.element in r.elements), key=lambda m: -m.power)
        if {m.element for m in holders} < r.elements:
            continue
        if r.converter and not any(r.name in m.team.get("enables", []) for m in built):
            continue
        rest = sorted((m for m in built if m.element not in r.elements), key=lambda m: -m.power)
        pool = holders[:10] + rest[: pool_limit - min(10, len(holders))]
        pool.sort(key=lambda m: -m.power)  # the search wants strongest first
        if len(pool) < 4:
            continue
        facts = _facts(pool)
        search = _Search(facts, (), 4, bounded=len({id(m) for m in pool}) == len(pool))
        best: tuple[int, tuple[int, ...]] | None = None

        def keep(team: tuple[int, ...], score: int, r=r, facts=facts, search=search) -> None:
            nonlocal best
            if (best is None or score > best[0]) and main_reaction(
                tuple(facts[i] for i in team)
            ) == r.shown:
                best = (score, team)
                search.floor = score + 1

        search.run(keep)
        if best is not None:
            found.append((r, score_team(tuple(pool[i] for i in best[1]), enablers)))
    found.sort(key=lambda rt: -rt[1].score)
    return found
