"""All gacha rates, thresholds and rule switches.

The rules are unofficial community findings. Every number carries a source note;
re-check them every patch (see the project notes, "Per-patch maintenance").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Track(StrEnum):
    """A pity track: banners that share one pity counter."""

    CHARACTER = "character"
    WEAPON = "weapon"
    STANDARD = "standard"
    CHRONICLED = "chronicled"
    BEGINNER = "beginner"


# gacha_type as returned by getGachaLog → pity track. "400" (second character banner)
# shares pity and guarantee with "301".
GACHA_TYPE_TRACK: dict[str, Track] = {
    "100": Track.BEGINNER,
    "200": Track.STANDARD,
    "301": Track.CHARACTER,
    "400": Track.CHARACTER,
    "302": Track.WEAPON,
    "500": Track.CHRONICLED,
}

# gacha_type values to request from the API; "400" records come back inside "301".
QUERY_GACHA_TYPES: tuple[str, ...] = ("301", "302", "500", "200", "100")


@dataclass(frozen=True)
class RateCurve:
    """Chance of hitting a rarity on the n-th pull since the last hit of that rarity.

    p(n) = base                                  for n < soft_start
    p(n) = base + step * (n - soft_start + 1)    for soft_start <= n < hard
    p(n) = 1                                     for n >= hard
    """

    base: float
    soft_start: int
    step: float
    hard: int

    def prob(self, n: int) -> float:
        if n >= self.hard:
            return 1.0
        if n < self.soft_start:
            return self.base
        return min(1.0, self.base + self.step * (n - self.soft_start + 1))


class FeaturedRule(StrEnum):
    NONE = "none"  # standard / beginner: nothing is featured
    FIFTY_FIFTY = "fifty_fifty"  # character event: 50/50, guarantee, Capturing Radiance
    EPITOMIZED = "epitomized"  # weapon event: two featured, a chosen target, fate points
    CHRONICLED = "chronicled"  # chronicled: a chosen target, fate points


@dataclass(frozen=True)
class RadianceRules:
    """Capturing Radiance (5.0+): a hidden counter that raises 50/50 odds after losses.

    Community model (OneBST / GGanalysis `CapturingRadianceModel`), matching the official
    facts (Radiance only on a 50/50, guaranteed after 3 losses in a row, 55% consolidated):
    - a lost 50/50 adds 1 to the counter (max `max_counter`)
    - a natural win subtracts 1 (min 0)
    - Radiance triggers with `trigger[c]` on a 50/50 and resets the counter to `reset_to`
    A natural win and a Radiance win look the same in wish history.
    """

    active_from: datetime
    trigger: tuple[float, ...]  # chance Radiance triggers on a 50/50 at counter c
    base_win: float
    max_counter: int
    reset_to: int
    fresh_counter: int  # counter of an account whose history starts after `active_from`

    def trigger_chance(self, counter: int) -> float:
        return self.trigger[min(counter, len(self.trigger) - 1)]

    def win_chance(self, counter: int) -> float:
        t = self.trigger_chance(counter)
        return t + (1.0 - t) * self.base_win

    def transitions(self, counter: int) -> list[tuple[float, bool, int]]:
        """(probability, won, next counter) for one 50/50 at `counter`."""
        t = self.trigger_chance(counter)
        rest = 1.0 - t
        out = [(t, True, self.reset_to)] if t > 0 else []
        if rest > 0:
            out.append((rest * self.base_win, True, max(0, counter - 1)))
            out.append((rest * (1.0 - self.base_win), False, min(self.max_counter, counter + 1)))
        return out

    def after_loss(self, counter: int) -> int | None:
        """None: a loss at this counter is impossible."""
        if self.trigger_chance(counter) >= 1.0:
            return None
        return min(self.max_counter, counter + 1)

    def after_observed_win(self, counter: int) -> int:
        # A win where Radiance is guaranteed was a Radiance win; elsewhere the trigger chance
        # is tiny, so treat the win as natural.
        if self.trigger_chance(counter) >= 1.0:
            return self.reset_to
        return max(0, counter - 1)


@dataclass(frozen=True)
class TrackRules:
    track: Track
    five: RateCurve
    four: RateCurve
    featured_rule: FeaturedRule
    # Chance that a 5★ which isn't guaranteed is a featured item.
    featured_five_chance: float = 0.0
    # Chance that a featured 5★ is the user's chosen target when two items are featured
    # (weapon banner) and no fate point is banked.
    target_share_of_featured: float = 1.0
    featured_four_chance: float = 0.0
    fate_points_max: int = 0
    fate_points_reset_at_banner_end: bool = False


@dataclass(frozen=True)
class GachaRules:
    tracks: dict[Track, TrackRules]
    radiance: RadianceRules | None
    # False: a 5★ doesn't reset the 4★ counter; a 4★ that was due slips to the next pull.
    five_star_resets_four_star_pity: bool
    # True: Beginners' Wish pulls count toward Standard pity.
    beginner_shares_standard_pity: bool
    primos_per_pull: int = 160
    starglitter_per_pull: int = 5
    notes: dict[str, str] = field(default_factory=dict)


# --- Default rules ------------------------------------------------------------------------
# Rate model: OneBST's fit to 9.45M wishes, used by the Fandom wiki and GGanalysis
# (5★ base 0.6% / +6% per pull from 74 / hard 90; weapon 0.7% / +7% from 63 / hard 80,
# effectively 77; 4★ 5.1% / +51% from 9; weapon 4★ 6% / +60% from 8). Gives 62.30 and
# 53.25 average pulls per 5★, matching the official consolidated 1.6% and 1.85%.
# Chronicled soft pity has no large-sample check; it's assumed equal to the character banner.
# All sources: docs/research/pity-rules.md (verified 2026-09-29, game version 7.1).

_CHAR_FIVE = RateCurve(base=0.006, soft_start=74, step=0.06, hard=90)
_CHAR_FOUR = RateCurve(base=0.051, soft_start=9, step=0.51, hard=10)
_WEAPON_FIVE = RateCurve(base=0.007, soft_start=63, step=0.07, hard=80)
_WEAPON_FOUR = RateCurve(base=0.060, soft_start=8, step=0.60, hard=10)

DEFAULT_RULES = GachaRules(
    tracks={
        Track.CHARACTER: TrackRules(
            track=Track.CHARACTER,
            five=_CHAR_FIVE,
            four=_CHAR_FOUR,
            featured_rule=FeaturedRule.FIFTY_FIFTY,
            featured_five_chance=0.5,
            featured_four_chance=0.5,
        ),
        Track.WEAPON: TrackRules(
            track=Track.WEAPON,
            five=_WEAPON_FIVE,
            four=_WEAPON_FOUR,
            featured_rule=FeaturedRule.EPITOMIZED,
            featured_five_chance=0.75,
            target_share_of_featured=0.5,
            featured_four_chance=0.75,
            fate_points_max=1,
            fate_points_reset_at_banner_end=True,
        ),
        Track.STANDARD: TrackRules(
            track=Track.STANDARD,
            five=_CHAR_FIVE,
            four=_CHAR_FOUR,
            featured_rule=FeaturedRule.NONE,
        ),
        # Chronicled Wish (4.5+) and Lightrace Wish (6.7+) share this track and gacha_type 500.
        # 50% the chosen item, 1 fate point, pity carries over, fate points reset at banner
        # end, no featured 4★.
        Track.CHRONICLED: TrackRules(
            track=Track.CHRONICLED,
            five=_CHAR_FIVE,
            four=_CHAR_FOUR,
            featured_rule=FeaturedRule.CHRONICLED,
            featured_five_chance=0.5,
            fate_points_max=1,
            fate_points_reset_at_banner_end=True,
        ),
        Track.BEGINNER: TrackRules(
            track=Track.BEGINNER,
            five=_CHAR_FIVE,
            four=_CHAR_FOUR,
            featured_rule=FeaturedRule.NONE,
        ),
    },
    radiance=RadianceRules(
        active_from=datetime(2024, 8, 28),  # version 5.0
        # Official base trigger chance 0.018%; guaranteed at counter 3.
        trigger=(0.00018, 0.00018, 0.00018, 1.0),
        base_win=0.5,
        max_counter=3,
        reset_to=1,
        # Official: "guaranteed after losing 3 in a row" → a fresh account starts at 0.
        # UNCONFIRMED: the counter of accounts that already existed at 5.0 is unknown.
        fresh_counter=0,
    ),
    # A 5★ doesn't reset the 4★ counter; a 4★ that was due slips to the next pull.
    five_star_resets_four_star_pity=False,
    # UNCONFIRMED; UIGF, paimon.moe and HoYo.Gacha all keep Beginners' separate.
    beginner_shares_standard_pity=False,
)
