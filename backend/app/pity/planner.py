"""Exact DP for "what are my odds of getting X within N pulls?".

Each planner walks a Markov chain over the banner state one pull at a time and records
the probability that the goal has been reached after every pull, so one run gives the
whole probability-vs-pulls curve.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Literal

import numpy as np

from .config import DEFAULT_RULES, GachaRules, Track
from .model import hit_probs, pulls_pmf


@dataclass(frozen=True)
class CharacterStart:
    pity: int = 0
    guaranteed: bool = False
    radiance: int = 0


@dataclass(frozen=True)
class TargetedStart:
    """Weapon (Epitomized Path) or Chronicled (Chronicled Path) banner."""

    pity: int = 0
    guaranteed: bool = False  # weapon only: next 5★ is one of the featured weapons
    fate_points: int = 0


@dataclass(frozen=True)
class Curve:
    """cdf[n] = P(goal reached within n pulls). cdf[-1] is 1 (the goal is always reachable)."""

    cdf: np.ndarray

    def within(self, pulls: int) -> float:
        if pulls < 0:
            return 0.0
        return float(self.cdf[min(pulls, len(self.cdf) - 1)])

    def pulls_for(self, prob: float) -> int:
        """Fewest pulls that reach the goal with at least `prob` probability."""
        return int(np.searchsorted(self.cdf, prob - 1e-12))

    @property
    def expected(self) -> float:
        return float(np.sum(1.0 - self.cdf[:-1]))

    @property
    def pmf(self) -> np.ndarray:
        return np.diff(self.cdf, prepend=0.0)


def character_curve(
    copies: int, start: CharacterStart | None = None, rules: GachaRules = DEFAULT_RULES
) -> Curve:
    """Pulls needed for `copies` featured 5★ characters on the character event banner."""
    start = start or CharacterStart()
    if copies < 1:
        return Curve(np.ones(1))
    tr = rules.tracks[Track.CHARACTER]
    rad = rules.radiance
    n_rad = rad.max_counter + 1 if rad else 1
    hard = tr.five.hard
    p_hit = hit_probs(tr.five)[:, None, None]
    horizon = copies * 2 * hard

    # mass[k, pity, guaranteed, radiance] with k featured copies obtained so far.
    mass = np.zeros((copies, hard, 2, n_rad))
    mass[0, start.pity, int(start.guaranteed), min(start.radiance, n_rad - 1)] = 1.0
    cdf = np.zeros(horizon + 1)
    done = 0.0
    for t in range(1, horizon + 1):
        hits = (mass * p_hit).sum(axis=1)  # [k, g, r]
        misses = mass * (1.0 - p_hit)
        mass = np.zeros_like(mass)
        mass[:, 1:] = misses[:, :-1]
        for k in range(copies):
            for r in range(n_rad):
                on_guarantee, on_fifty = hits[k, 1, r], hits[k, 0, r]
                # Guaranteed pulls leave the Radiance counter alone.
                gained = [(on_guarantee, r)]
                if rad:
                    for p, won, r_next in rad.transitions(r):
                        if won:
                            gained.append((on_fifty * p, r_next))
                        else:
                            mass[k, 0, 1, r_next] += on_fifty * p
                else:
                    win = tr.featured_five_chance
                    gained.append((on_fifty * win, 0))
                    mass[k, 0, 1, 0] += on_fifty * (1.0 - win)
                for amount, r_next in gained:
                    if k + 1 == copies:
                        done += amount
                    else:
                        mass[k + 1, 0, 0, r_next] += amount
        cdf[t] = done
    cdf[-1] = 1.0
    return Curve(np.minimum(cdf, 1.0))


@dataclass(frozen=True)
class PullThenSave:
    now: float  # P(today's featured 5★ before their banner ends)
    later: float  # P(a later featured 5★ by their date), after pulling today first
    both: float


def pull_then_save(
    now_pulls: int,
    later_pulls: int,
    start: CharacterStart | None = None,
    rules: GachaRules = DEFAULT_RULES,
) -> PullThenSave:
    """Pull on today's character banner until its featured 5★ comes or `now_pulls` run out,
    then save for a featured 5★ on a later banner. `later_pulls` counts every pull you'll have
    had by then, including the ones spent today. Pity, guarantee and Radiance carry over, so
    a 5★ that misses today's banner can still be the later one."""
    start = start or CharacterStart()
    tr = rules.tracks[Track.CHARACTER]
    rad = rules.radiance
    n_rad = rad.max_counter + 1 if rad else 1
    hard = tr.five.hard
    p_hit = hit_probs(tr.five)[:, None, None]
    now_pulls = max(0, min(now_pulls, later_pulls))

    # mass[k, pity, guaranteed, radiance], k = 1 once today's 5★ is in hand.
    mass = np.zeros((2, hard, 2, n_rad))
    mass[0, start.pity, int(start.guaranteed), min(start.radiance, n_rad - 1)] = 1.0
    got_now = got_later = got_both = 0.0
    for t in range(1, max(0, later_pulls) + 1):
        hits = (mass * p_hit).sum(axis=1)  # [k, g, r]
        misses = mass * (1.0 - p_hit)
        mass = np.zeros_like(mass)
        mass[:, 1:] = misses[:, :-1]
        for k in (0, 1):
            for r in range(n_rad):
                on_guarantee, on_fifty = hits[k, 1, r], hits[k, 0, r]
                gained = [(on_guarantee, r)]  # guaranteed pulls leave the Radiance counter alone
                if rad:
                    for p, won, r_next in rad.transitions(r):
                        if won:
                            gained.append((on_fifty * p, r_next))
                        else:
                            mass[k, 0, 1, r_next] += on_fifty * p
                else:
                    win = tr.featured_five_chance
                    gained.append((on_fifty * win, 0))
                    mass[k, 0, 1, 0] += on_fifty * (1.0 - win)
                for amount, r_next in gained:
                    if k == 1:
                        got_later += amount
                        got_both += amount
                    elif t <= now_pulls:
                        got_now += amount
                        mass[1, 0, 0, r_next] += amount
                    else:  # today's banner is over: this 5★ is the later one
                        got_later += amount
    return PullThenSave(min(got_now, 1.0), min(got_later, 1.0), min(got_both, 1.0))


@dataclass(frozen=True)
class Goal:
    kind: Literal["character", "weapon"]  # a featured 5★ character, or a charted 5★ weapon
    pulls: int  # every pull you'll have had by this goal's deadline
    # Two weapons with the same `banner` are on one banner: missing the charted one often
    # means getting the other.
    banner: str | None = None


def _character_kernel(start: CharacterStart, rules: GachaRules) -> np.ndarray:
    """kernel[t, r]: P(the next featured 5★ comes on pull t, leaving the Radiance counter r)."""
    tr = rules.tracks[Track.CHARACTER]
    rad = rules.radiance
    n_rad = rad.max_counter + 1 if rad else 1
    hard = tr.five.hard
    p_hit = hit_probs(tr.five)[:, None, None]
    mass = np.zeros((hard, 2, n_rad))
    mass[start.pity, int(start.guaranteed), min(start.radiance, n_rad - 1)] = 1.0
    out = np.zeros((2 * hard + 1, n_rad))
    for t in range(1, 2 * hard + 1):
        hits = (mass * p_hit).sum(axis=0)  # [g, r]
        misses = mass * (1.0 - p_hit)
        mass = np.zeros_like(mass)
        mass[1:] = misses[:-1]
        for r in range(n_rad):
            on_guarantee, on_fifty = hits[1, r], hits[0, r]
            out[t, r] += on_guarantee  # guaranteed pulls leave the Radiance counter alone
            if rad:
                for p, won, r_next in rad.transitions(r):
                    if won:
                        out[t, r_next] += on_fifty * p
                    else:
                        mass[0, 1, r_next] += on_fifty * p
            else:
                win = tr.featured_five_chance
                out[t, 0] += on_fifty * win
                mass[0, 1, 0] += on_fifty * (1.0 - win)
    return out


def _either_weapon(start: TargetedStart, rules: GachaRules) -> tuple[np.ndarray, np.ndarray]:
    """Charting one of a banner's two 5★ weapons when you want both, with no fate point:
    P(it comes on pull t), split by whether the other came first. (The Epitomized Path gives
    it at the second 5★ at the latest.)"""
    tr = rules.tracks[Track.WEAPON]
    first, second = pulls_pmf(tr.five, start.pity), pulls_pmf(tr.five)
    later = np.convolve(first, second)
    featured = 1.0 if start.guaranteed else tr.featured_five_chance
    charted = featured * tr.target_share_of_featured
    alone = later * (1.0 - featured)  # a standard 5★ first
    alone[: len(first)] += first * charted  # it's the first 5★
    return alone, later * (featured - charted)


def plan_goals(
    goals: list[Goal],
    character_start: CharacterStart | None = None,
    weapon_start: TargetedStart | None = None,
    rules: GachaRules = DEFAULT_RULES,
) -> list[float]:
    """Several goals from one pull budget, pulled for in order (sort them by deadline).

    After each goal: P(every goal so far is in hand by its own deadline). Characters share
    the character banners' pity, guarantee and Radiance; weapons share the weapon banner's
    pity and guarantee. Each weapon goal starts with no fate points (they reset when a
    banner ends, and after the charted weapon)."""
    character_start = character_start or CharacterStart()
    weapon_start = replace(weapon_start or TargetedStart(), fate_points=0)
    rad = rules.radiance
    n_rad = rad.max_counter + 1 if rad else 1
    top = max((g.pulls for g in goals), default=0)

    # mass[used, r]: every goal so far done with `used` pulls; r = the Radiance counter.
    # Before the first character goal, the character banners are in the player's own state.
    mass = np.zeros((max(top, 0) + 1, n_rad))
    mass[0, min(character_start.radiance, n_rad - 1)] = 1.0
    spare = np.zeros_like(mass)  # the same, with this weapon banner's other 5★ as well
    char_kernels = [_kernel(CharacterStart(0, False, r), rules) for r in range(n_rad)]
    first_char = _kernel(character_start, rules)
    char_seen = False

    def after(goal: Goal, pmf: np.ndarray) -> np.ndarray:
        """`mass` once something taking pmf[t] pulls is done too, if by the deadline."""
        limit = max(0, min(goal.pulls, top))
        new = np.zeros_like(mass)
        for r in range(n_rad):
            if mass[:, r].any():
                new[: limit + 1, r] = np.convolve(mass[:, r], pmf)[: limit + 1]
        return new

    ladder = []
    for i, goal in enumerate(goals):
        if goal.kind == "character":
            limit = max(0, min(goal.pulls, top))
            new = np.zeros_like(mass)
            for r in range(n_rad):
                if not mass[:, r].any():
                    continue
                kernel = char_kernels[r] if char_seen else first_char
                for r_next in range(n_rad):
                    got = np.convolve(mass[:, r], kernel[:, r_next])
                    new[: limit + 1, r_next] += got[: limit + 1]
            mass, char_seen = new, True
        else:
            alone, with_other = _either_weapon(weapon_start, rules)
            partner = goals[i + 1] if i + 1 < len(goals) else None
            if (
                partner is not None
                and partner.kind == "weapon"
                and goal.banner is not None
                and partner.banner == goal.banner
            ):
                mass, spare = after(goal, alone), after(goal, with_other)
            else:
                # (Any spare from the goal before is this one, already in hand.)
                both = alone + with_other
                mass = after(goal, both) + spare
                spare = np.zeros_like(mass)
            weapon_start = TargetedStart()
        ladder.append(float(min(mass.sum() + spare.sum(), 1.0)))
    return ladder


@lru_cache(maxsize=256)
def _default_kernel(start: CharacterStart) -> np.ndarray:
    return _character_kernel(start, DEFAULT_RULES)


def _kernel(start: CharacterStart, rules: GachaRules) -> np.ndarray:
    """`_character_kernel`, kept for the rules everyone uses (read it only)."""
    return _default_kernel(start) if rules is DEFAULT_RULES else _character_kernel(start, rules)


def targeted_curve(
    track: Track,
    copies: int,
    start: TargetedStart | None = None,
    rules: GachaRules = DEFAULT_RULES,
) -> Curve:
    """Pulls needed for `copies` of the chosen target on the weapon or chronicled banner."""
    start = start or TargetedStart()
    if copies < 1:
        return Curve(np.ones(1))
    tr = rules.tracks[track]
    fmax = tr.fate_points_max
    hard = tr.five.hard
    p_hit = hit_probs(tr.five)[:, None, None]
    horizon = copies * (fmax + 1) * hard

    # Split of a 5★ with no banked fate point, by guarantee state:
    # (P(target), P(featured non-target), P(standard)).
    featured = tr.featured_five_chance
    share = tr.target_share_of_featured
    has_standard = track is Track.WEAPON
    splits = {
        0: (featured * share, featured * (1 - share), 1 - featured if has_standard else 0.0),
        1: (share, 1 - share, 0.0),
    }
    if not has_standard:
        # Chronicled: a 5★ is either the target or another pool item.
        splits = {0: (featured, 1 - featured, 0.0), 1: (featured, 1 - featured, 0.0)}

    mass = np.zeros((copies, hard, 2, fmax + 1))
    mass[0, start.pity, int(start.guaranteed and has_standard), min(start.fate_points, fmax)] = 1.0
    cdf = np.zeros(horizon + 1)
    done = 0.0
    for t in range(1, horizon + 1):
        hits = (mass * p_hit).sum(axis=1)  # [k, g, f]
        misses = mass * (1.0 - p_hit)
        mass = np.zeros_like(mass)
        mass[:, 1:] = misses[:, :-1]
        for k in range(copies):
            for g in (0, 1):
                for f in range(fmax + 1):
                    h = hits[k, g, f]
                    if h == 0.0:
                        continue
                    if f >= fmax:
                        p_target, p_other, p_std = 1.0, 0.0, 0.0
                    else:
                        p_target, p_other, p_std = splits[g]
                    if k + 1 == copies:
                        done += h * p_target
                    else:
                        mass[k + 1, 0, 0, 0] += h * p_target
                    f_next = min(fmax, f + 1)
                    mass[k, 0, 0, f_next] += h * p_other
                    mass[k, 0, 1, f_next] += h * p_std
        cdf[t] = done
    cdf[-1] = 1.0
    return Curve(np.minimum(cdf, 1.0))


def effective_hard(curve) -> int:
    """First pull count at which a hit is certain (77 on the weapon banner, not 80)."""
    return next(n for n in range(1, curve.hard + 1) if curve.prob(n) >= 1.0)


def character_worst_case(
    copies: int, start: CharacterStart | None = None, rules: GachaRules = DEFAULT_RULES
) -> int:
    """Most pulls the goal can take: every 50/50 lost, every 5★ at hard pity."""
    start = start or CharacterStart()
    hard = effective_hard(rules.tracks[Track.CHARACTER].five)
    first = max(1, hard - start.pity) + (0 if start.guaranteed else hard)
    return first + (copies - 1) * 2 * hard


def targeted_worst_case(
    track: Track, copies: int, start: TargetedStart | None = None, rules: GachaRules = DEFAULT_RULES
) -> int:
    start = start or TargetedStart()
    tr = rules.tracks[track]
    hard = effective_hard(tr.five)
    per_copy = (tr.fate_points_max + 1) * hard
    banked = start.fate_points >= tr.fate_points_max
    first = max(1, hard - start.pity) + (0 if banked else tr.fate_points_max * hard)
    return first + (copies - 1) * per_copy


def sequential(first: Curve, second: Curve) -> Curve:
    """Goal A then goal B from one shared pull budget (e.g. a character, then their weapon)."""
    cdf = np.convolve(first.pmf, second.pmf).cumsum()
    cdf[-1] = 1.0
    return Curve(np.minimum(cdf, 1.0))


@dataclass(frozen=True)
class Budget:
    primogems: int = 0
    fates: int = 0
    starglitter: int = 0
    daily_primogems: int = 0
    days: int = 0
    extra_primogems: int = 0

    def pulls(self, rules: GachaRules = DEFAULT_RULES) -> int:
        primos = self.primogems + self.daily_primogems * max(0, self.days) + self.extra_primogems
        return (
            self.fates
            + primos // rules.primos_per_pull
            + self.starglitter // rules.starglitter_per_pull
        )
