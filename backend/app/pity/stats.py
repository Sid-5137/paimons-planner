"""Luck statistics over a track's history."""

from __future__ import annotations

from dataclasses import dataclass
from math import comb

import numpy as np

from .config import DEFAULT_RULES, GachaRules, RateCurve, Track
from .engine import Outcome, TrackState
from .model import effective_fifty_fifty_rate, pulls_pmf


@dataclass(frozen=True)
class TrackStats:
    five_count: int
    avg_pity5: float | None  # over 5★ with a known pity
    known_pity_count: int
    # Share of players (under the rate model) who needed more pulls for the same number of
    # 5★: 0.8 → luckier than 80% of players.
    pity_luck: float | None
    fifty_fifty_won: int
    fifty_fifty_lost: int
    fifty_fifty_luck: float | None
    four_count: int
    avg_pity4: float | None


def track_stats(state: TrackState, rules: GachaRules = DEFAULT_RULES) -> TrackStats:
    tr = rules.tracks[state.track]
    fives = state.five_stars
    known = [r.pity for r in fives if r.pity is not None]
    fours = [r.pity for r in state.rows if r.wish.rank == 4 and r.pity is not None]
    won = sum(1 for r in fives if r.outcome is Outcome.WON)
    lost = sum(1 for r in fives if r.outcome is Outcome.LOST)

    p_win = None
    if state.track is Track.CHARACTER:
        p_win = effective_fifty_fifty_rate(rules.radiance, tr.featured_five_chance)
    elif tr.featured_five_chance:
        p_win = tr.featured_five_chance

    return TrackStats(
        five_count=len(fives),
        avg_pity5=float(np.mean(known)) if known else None,
        known_pity_count=len(known),
        pity_luck=pity_luck(known, tr.five) if known else None,
        fifty_fifty_won=won,
        fifty_fifty_lost=lost,
        fifty_fifty_luck=binomial_luck(won, won + lost, p_win) if p_win and won + lost else None,
        four_count=sum(1 for r in state.rows if r.wish.rank == 4),
        avg_pity4=float(np.mean(fours)) if fours else None,
    )


def pity_luck(pities: list[int], curve: RateCurve) -> float:
    """Share of players whose total pulls for len(pities) 5★ would be higher (mid-rank)."""
    pmf = pulls_pmf(curve)
    total = np.ones(1)
    for _ in pities:
        total = np.convolve(total, pmf)
    s = sum(pities)
    worse = float(total[s + 1 :].sum())
    same = float(total[s]) if s < len(total) else 0.0
    return worse + 0.5 * same


def binomial_luck(wins: int, n: int, p: float) -> float:
    """Share of players who'd win fewer 50/50s out of n (mid-rank)."""
    pmf = [comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(n + 1)]
    return float(sum(pmf[:wins]) + 0.5 * pmf[wins])
