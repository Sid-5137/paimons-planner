"""Endgame planner: Spiral Abyss (two teams, one per half) and Imaginarium Theater.

Pure functions on top of the team engine. Like the rest of `recommend/`, it's a rule-based
estimate with readable reasons, not a damage simulation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from app.recommend.teams import (
    SPECIAL_REACTION_ELEMENTS,
    SWIRLABLE,
    Member,
    TeamResult,
    best_teams,
    candidate_pool,
    score_team,
    team_scores,
)

ELEMENTS = ("Pyro", "Hydro", "Dendro", "Electro", "Cryo", "Anemo", "Geo")

# Reaction → elements the team needs. Swirl and Crystallize also need something to react
# with (checked in `_can_do`).
REACTION_ELEMENTS: dict[str, frozenset[str]] = {
    "Vaporize": frozenset({"Pyro", "Hydro"}),
    "Melt": frozenset({"Pyro", "Cryo"}),
    "Frozen": frozenset({"Hydro", "Cryo"}),
    "Shatter": frozenset({"Hydro", "Cryo"}),
    "Superconduct": frozenset({"Cryo", "Electro"}),
    "Overloaded": frozenset({"Pyro", "Electro"}),
    "Electro-Charged": frozenset({"Electro", "Hydro"}),
    "Burning": frozenset({"Pyro", "Dendro"}),
    "Bloom": frozenset({"Dendro", "Hydro"}),
    "Hyperbloom": frozenset({"Dendro", "Hydro", "Electro"}),
    "Burgeon": frozenset({"Dendro", "Hydro", "Pyro"}),
    "Quicken": frozenset({"Dendro", "Electro"}),
    "Aggravate": frozenset({"Dendro", "Electro"}),
    "Spread": frozenset({"Dendro", "Electro"}),
    "Swirl": frozenset({"Anemo"}),
    "Crystallize": frozenset({"Geo"}),
    **SPECIAL_REACTION_ELEMENTS,
}
# Longest first, so "Stellar Swirl" is matched before "Swirl" and "Electro-Charged" before
# the element "Electro".
_REACTION_RE = re.compile(
    "|".join(
        re.escape(n).replace(r"\-", "[- ]")
        for n in sorted([*REACTION_ELEMENTS, "Freeze"], key=len, reverse=True)
    )
)
_CANONICAL = {r.replace("-", " "): r for r in REACTION_ELEMENTS} | {"Freeze": "Frozen"}
_ELEMENT_RE = re.compile(r"\b(" + "|".join(ELEMENTS) + r")\b")

REACTION_FIT = 8  # the half rewards a reaction this team plays
ELEMENT_FIT = 3  # per character of an element the half boosts
MAX_FIT = 12


@dataclass(frozen=True)
class Focus:
    """What a stretch of the Abyss rewards, read from its ley line disorder text."""

    reactions: tuple[str, ...] = ()
    elements: tuple[str, ...] = ()
    text: tuple[str, ...] = ()


def parse_focus(lines: list[str]) -> Focus:
    reactions: list[str] = []
    elements: list[str] = []
    for line in lines:
        for m in _REACTION_RE.finditer(line):
            name = _CANONICAL[m.group(0).replace("-", " ")]
            if name not in reactions:
                reactions.append(name)
        rest = _REACTION_RE.sub(" ", line)
        if "DMG" in rest:
            for e in _ELEMENT_RE.findall(rest):
                if e not in elements:
                    elements.append(e)
    return Focus(tuple(reactions), tuple(elements), tuple(lines))


def _can_do(reaction: str, team: tuple[Member, ...], present: set[str] | None = None) -> bool:
    if present is None:
        present = {m.element for m in team}
    if not REACTION_ELEMENTS[reaction] <= present:
        return False
    if reaction == "Swirl":
        return bool(present & SWIRLABLE)
    if reaction == "Crystallize":
        return bool(present & SWIRLABLE)
    if reaction in SPECIAL_REACTION_ELEMENTS:
        return any(reaction in m.team.get("enables", []) for m in team)
    return True


@dataclass
class Fit:
    bonus: int
    reasons: list[str] = field(default_factory=list)


def fit(team: tuple[Member, ...], focus: Focus) -> Fit:
    bonus = 0
    reasons: list[str] = []
    playable = [r for r in focus.reactions if _can_do(r, team)]
    if playable:
        bonus += REACTION_FIT
        reasons.append(f"Plays {playable[0]}, which this half boosts.")
    for element in focus.elements:
        n = sum(1 for m in team if m.element == element)
        if n:
            bonus += ELEMENT_FIT * n
            who = f"{n} {element} characters use" if n > 1 else f"1 {element} character uses"
            reasons.append(f"{who} the {element} bonus.")
    return Fit(min(bonus, MAX_FIT), reasons)


def _fit_bonus(team: tuple[Member, ...], focus: Focus) -> int:
    """fit(team, focus).bonus, without writing the reasons."""
    bonus = 0
    if focus.reactions:
        present = {m.element for m in team}
        if any(_can_do(r, team, present) for r in focus.reactions):
            bonus += REACTION_FIT
    for element in focus.elements:
        n = sum(1 for m in team if m.element == element)
        if n:
            bonus += ELEMENT_FIT * n
    return min(bonus, MAX_FIT)


@dataclass
class HalfPlan:
    team: TeamResult
    fit: Fit

    @property
    def value(self) -> int:
        return self.team.score + self.fit.bonus


@dataclass
class AbyssPlan:
    first: HalfPlan | None
    second: HalfPlan | None
    note: str | None = None


def abyss_plan(
    members: list[Member],
    enablers: dict[str, list[str]],
    first: Focus,
    second: Focus,
    pool_limit: int = 16,
    shortlist: int = 250,
) -> AbyssPlan:
    """Two teams with no shared character, one per half, as strong as possible together.

    Both halves must be cleared, so the plan maximises the weaker half first and the total
    second. Each half's team gets a bonus for using what that half's disorder boosts.
    Every team is scored (numbers only); only the two chosen are explained.
    """
    pool = candidate_pool(members, pool_limit)
    by_name = {m.name: m for m in pool}
    if len(pool) < 4:
        return AbyssPlan(None, None, "Level at least 4 characters to 20+ to plan the Abyss.")
    combos = list(combinations(pool, 4))
    scores = team_scores(pool)
    names = [tuple(m.name for m in combo) for combo in combos]
    teams = [tuple(by_name[n] for n in team) for team in names]

    def ranked(focus: Focus) -> tuple[list[int], list[int]]:
        """(each team's value for this half, the best `shortlist` teams best first)."""
        values = [s + _fit_bonus(team, focus) for s, team in zip(scores, teams, strict=True)]
        return values, sorted(range(len(values)), key=lambda j: -values[j])[:shortlist]

    def plan(j: int, focus: Focus) -> HalfPlan:
        return HalfPlan(score_team(combos[j], enablers), fit(teams[j], focus))

    (first_value, firsts), (second_value, seconds) = ranked(first), ranked(second)
    if len(pool) < 8:
        return AbyssPlan(
            plan(firsts[0], first),
            None,
            f"You have {len(pool)} levelled characters; the Abyss needs 8 (two teams of four). "
            "Here's your best team for the first half.",
        )
    best: tuple[tuple[int, int], int, int] | None = None
    for a in firsts:
        if best and first_value[a] < best[0][0]:
            break  # no later first-half team can raise the weaker half
        used = set(names[a])
        b = next((p for p in seconds if used.isdisjoint(names[p])), None)
        if b is None:
            continue
        key = (min(first_value[a], second_value[b]), first_value[a] + second_value[b])
        if best is None or key > best[0]:
            best = (key, a, b)
    if best is None:
        return AbyssPlan(
            plan(firsts[0], first), None, "Couldn't find two teams without sharing characters."
        )
    return AbyssPlan(plan(best[1], first), plan(best[2], second))


def second_team_options(
    members: list[Member],
    enablers: dict[str, list[str]],
    taken: set[str] | frozenset[str],
    focus: Focus,
    k: int = 3,
    pool_limit: int = 16,
) -> list[HalfPlan]:
    """The best `k` teams for one Abyss half from built characters not in `taken` (the
    other half's team: a character fights in only one), best first by team score plus the
    half's fit bonus. Each shares at most 2 members with every team above it, so the
    options differ; none when fewer than 4 characters are left."""
    pool = candidate_pool([m for m in members if m.name not in taken], pool_limit)
    if len(pool) < 4:
        return []
    combos = list(combinations(pool, 4))
    values = [
        s + _fit_bonus(team, focus) for s, team in zip(team_scores(pool), combos, strict=True)
    ]
    picked: list[tuple[Member, ...]] = []
    for j in sorted(range(len(combos)), key=lambda j: -values[j]):
        names = {m.name for m in combos[j]}
        if all(len(names & {m.name for m in p}) <= 2 for p in picked):
            picked.append(combos[j])
            if len(picked) == k:
                break
    return [HalfPlan(score_team(team, enablers), fit(team, focus)) for team in picked]


# --- Imaginarium Theater ------------------------------------------------------------------


@dataclass
class Difficulty:
    name: str
    acts: int
    needed: int
    min_level: int
    have: int
    ok: bool
    level_up: list[dict[str, Any]]  # owned characters to level, closest first


@dataclass
class TheaterPlan:
    cast: list[Member]  # everyone you can bring at the lowest difficulty (incl. trials)
    difficulties: list[Difficulty]
    teams: list[TeamResult]
    missing_guests: list[str]


def theater_plan(
    owned: list[Member],
    season: dict[str, Any],
    difficulties: list[dict[str, Any]],
    trials: dict[str, Member],
    enablers: dict[str, list[str]],
    team_count: int = 3,
) -> TheaterPlan:
    """Who can take part this season, how far that gets you, and teams with no overlap.

    `trials` holds the game's trial version of each Opening Character. Opening Characters
    always count: yours once it's levelled enough to enter (owning one adds a season-long
    stat bonus), else the trial.
    """
    elements = set(season.get("elements") or [])
    guests = set(season.get("special_guests") or [])
    opening = list(season.get("opening") or [])
    by_name = {m.name: m for m in owned}

    regular = [
        m
        for m in owned
        if (m.element in elements or m.name in guests) and m.name not in set(opening)
    ]
    lowest = min((int(d["min_level"]) for d in difficulties), default=1)
    opening_cast: list[Member] = []
    for name in opening:
        mine, trial = by_name.get(name), trials.get(name)
        if mine and mine.power > 0 and (mine.level >= lowest or trial is None):
            opening_cast.append(mine)
        elif trial:
            opening_cast.append(trial)

    out: list[Difficulty] = []
    for d in difficulties:
        need, lvl = int(d["characters"]), int(d["min_level"])
        have = sum(1 for m in regular if m.level >= lvl) + len(opening_cast)
        short = max(0, need - have)
        below = sorted(
            (m for m in regular if m.level < lvl), key=lambda m: (-m.level, -m.power, m.name)
        )
        out.append(
            Difficulty(
                name=d["name"],
                acts=int(d["acts"]),
                needed=need,
                min_level=lvl,
                have=have,
                ok=short == 0,
                level_up=[{"name": m.name, "level": m.level} for m in below[:short]],
            )
        )

    cast = [m for m in regular if m.level >= lowest] + opening_cast
    return TheaterPlan(
        cast=cast,
        difficulties=out,
        teams=disjoint_teams(cast, enablers, team_count),
        missing_guests=sorted(guests - set(by_name)),
    )


def disjoint_teams(
    members: list[Member], enablers: dict[str, list[str]], count: int, pool_limit: int = 16
) -> list[TeamResult]:
    """Up to `count` teams that share no character: the best team, then the best of the rest…"""
    left = list(members)
    picked: list[TeamResult] = []
    for _ in range(count):
        found = best_teams(left, enablers, k=1, pool_limit=pool_limit)
        if not found:
            break
        best = found[0]
        picked.append(best)
        left = [m for m in left if m.name not in best.members]
    return picked
