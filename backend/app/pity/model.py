"""Probability distributions implied by the rate config."""

from __future__ import annotations

import numpy as np

from .config import RadianceRules, RateCurve


def hit_probs(curve: RateCurve) -> np.ndarray:
    """p[i] = chance that the pull with pity i + 1 is a hit (i = 0 .. hard - 1)."""
    return np.array([curve.prob(n) for n in range(1, curve.hard + 1)])


def pulls_pmf(curve: RateCurve, start_pity: int = 0) -> np.ndarray:
    """pmf[k] = P(next hit takes exactly k more pulls), given `start_pity` pulls already made.

    Index 0 is always 0. The array ends at the pull that reaches hard pity.
    """
    if not 0 <= start_pity < curve.hard:
        raise ValueError(f"start_pity must be in [0, {curve.hard})")
    probs = hit_probs(curve)[start_pity:]
    pmf = np.zeros(len(probs) + 1)
    alive = 1.0
    for k, p in enumerate(probs, start=1):
        pmf[k] = alive * p
        alive *= 1.0 - p
    return pmf


def expected_pulls(curve: RateCurve) -> float:
    pmf = pulls_pmf(curve)
    return float(np.dot(np.arange(len(pmf)), pmf))


def effective_fifty_fifty_rate(radiance: RadianceRules | None, base: float = 0.5) -> float:
    """Long-run share of 50/50s won, following the Radiance counter's stationary distribution."""
    if radiance is None:
        return base
    size = radiance.max_counter + 1
    transition = np.zeros((size, size))
    for c in range(size):
        for p, _won, nxt in radiance.transitions(c):
            transition[c, nxt] += p
    dist = np.full(size, 1.0 / size)
    for _ in range(10_000):
        nxt = dist @ transition
        if np.abs(nxt - dist).max() < 1e-14:
            break
        dist = nxt
    return float(sum(dist[c] * radiance.win_chance(c) for c in range(size)))
