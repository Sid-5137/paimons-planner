"""Wish history → per-track pity state.

Pure module: takes normalized wishes plus a small game-data interface and returns state.
Pity state is always derived from the full stored history, never stored.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from .config import DEFAULT_RULES, GACHA_TYPE_TRACK, FeaturedRule, GachaRules, Track


class Tri(StrEnum):
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class Outcome(StrEnum):
    WON = "won"  # featured 5★ on a 50/50 (character) or 75/25 (weapon)
    LOST = "lost"  # standard 5★ where a featured one was possible
    GUARANTEED = "guaranteed"  # featured item or target via guarantee / fate point
    FEATURED = "featured"  # featured, but can't tell whether it was won or guaranteed
    TARGET = "target"  # weapon/chronicled: the chosen target, without a banked fate point
    OFF_TARGET = "off_target"  # weapon/chronicled: a banner item that wasn't the target
    NONE = "none"  # standard/beginner: nothing is featured
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Wish:
    id: str  # 19-digit string; order wishes by int(id), never by time
    gacha_type: str
    time: datetime  # server-local, naive
    name: str
    item_type: str  # "Character" | "Weapon"
    rank: int

    @property
    def track(self) -> Track:
        return GACHA_TYPE_TRACK[self.gacha_type]


@dataclass(frozen=True)
class Banner:
    id: str
    gacha_type: str  # "301" and "400" are the two side-by-side character banners
    start: datetime  # server-local, naive
    end: datetime
    featured5: tuple[str, ...]
    featured4: tuple[str, ...] = ()

    @property
    def track(self) -> Track:
        return GACHA_TYPE_TRACK[self.gacha_type]


class GameData(Protocol):
    def is_standard_five(self, name: str, when: datetime) -> bool:
        """True if `name` was in the standard 5★ pool at `when`."""
        ...

    def banner_at(self, gacha_type: str, when: datetime) -> Banner | None: ...


@dataclass(frozen=True)
class TrackOverride:
    """What the user knows about the state before their earliest imported wish."""

    # The earliest imported wish is the account's first wish on this track.
    history_complete: bool = False
    guarantee: Tri | None = None
    radiance: int | None = None


@dataclass(frozen=True)
class EngineInputs:
    targets: dict[str, str] = field(default_factory=dict)  # banner id → chosen target name
    overrides: dict[Track, TrackOverride] = field(default_factory=dict)


@dataclass(frozen=True)
class WishRow:
    wish: Wish
    pity: int | None  # 4★/5★: pulls since the previous hit of that rarity, including this one
    outcome: Outcome | None  # 5★ only
    banner_id: str | None


@dataclass
class TrackState:
    track: Track
    total_pulls: int = 0
    pity5: int = 0  # pulls since the last 5★
    pity5_exact: bool = False  # False → "at least pity5" (no 5★ seen and history not complete)
    pity4: int = 0
    pity4_exact: bool = False
    guarantee: Tri = Tri.UNKNOWN  # next 5★ is guaranteed featured
    # Capturing Radiance counter values still consistent with the history (character track
    # only). One value means the counter is known.
    radiance: frozenset[int] | None = None
    fate_points: int | None = None  # weapon/chronicled
    banner_id: str | None = None  # banner of the latest wish
    rows: list[WishRow] = field(default_factory=list)
    anomalies: list[str] = field(default_factory=list)

    @property
    def five_stars(self) -> list[WishRow]:
        return [r for r in self.rows if r.wish.rank == 5]

    @property
    def radiance_value(self) -> int | None:
        if self.radiance is not None and len(self.radiance) == 1:
            return next(iter(self.radiance))
        return None


def dedupe_sorted(wishes: Iterable[Wish]) -> list[Wish]:
    """Drop duplicate ids (first one wins) and order by id."""
    by_id: dict[str, Wish] = {}
    for w in wishes:
        by_id.setdefault(w.id, w)
    return sorted(by_id.values(), key=lambda w: int(w.id))


BEGINNER_PULLS = 20


def history_looks_complete(wishes: Iterable[Wish]) -> bool:
    """True when the imported history must start at the account's very first wish.

    Signal: all 20 Beginners' Wishes are present and they're the earliest wishes. Players use
    that banner right after starting the game, so nothing can have been cut off before it.
    """
    ordered = dedupe_sorted(wishes)
    if not ordered or ordered[0].track is not Track.BEGINNER:
        return False
    return sum(1 for w in ordered if w.track is Track.BEGINNER) >= BEGINNER_PULLS


def pity_track(w: Wish, rules: GachaRules) -> Track:
    t = w.track
    if t is Track.BEGINNER and rules.beginner_shares_standard_pity:
        return Track.STANDARD
    return t


def compute_states(
    wishes: Iterable[Wish],
    game: GameData,
    inputs: EngineInputs | None = None,
    rules: GachaRules = DEFAULT_RULES,
) -> dict[Track, TrackState]:
    inputs = inputs or EngineInputs()
    grouped: dict[Track, list[Wish]] = {}
    for w in dedupe_sorted(wishes):
        grouped.setdefault(pity_track(w, rules), []).append(w)
    # What the player told us about a track counts before their first wish on it, too.
    for t in inputs.overrides:
        if t is not Track.BEGINNER:
            grouped.setdefault(t, [])
    return {t: _run_track(t, ws, game, inputs, rules) for t, ws in grouped.items()}


def _run_track(
    track: Track, wishes: list[Wish], game: GameData, inputs: EngineInputs, rules: GachaRules
) -> TrackState:
    tr = rules.tracks[track]
    ov = inputs.overrides.get(track, TrackOverride())
    complete = ov.history_complete
    st = TrackState(track=track)
    if tr.featured_rule is not FeaturedRule.NONE:
        st.guarantee = ov.guarantee or (Tri.NO if complete else Tri.UNKNOWN)
    rad = rules.radiance
    if track is Track.CHARACTER and rad is not None:
        if ov.radiance is not None:
            st.radiance = frozenset({ov.radiance})
        elif complete and wishes and wishes[0].time >= rad.active_from:
            st.radiance = frozenset({rad.fresh_counter})
        else:
            st.radiance = frozenset(range(rad.max_counter + 1))
    if tr.fate_points_max:
        st.fate_points = 0 if complete else None

    n5 = n4 = 0
    seen5 = seen4 = complete
    fate_banner: str | None = None
    uses_banners = tr.featured_rule is not FeaturedRule.NONE

    for w in wishes:
        n5 += 1
        n4 += 1
        banner = game.banner_at(w.gacha_type, w.time) if uses_banners else None
        st.banner_id = banner.id if banner else None

        if tr.fate_points_reset_at_banner_end and banner is not None:
            # A banner change we actually observed means fate points were reset. For the
            # first imported wish we can't know whether earlier pulls on it fell outside
            # the history window.
            if fate_banner is not None and banner.id != fate_banner:
                st.fate_points = 0
            fate_banner = banner.id

        if w.rank == 5:
            pity = n5 if seen5 else None
            if pity is not None and pity > tr.five.hard:
                st.anomalies.append(
                    f"{w.name} ({w.time:%Y-%m-%d}) shows pity {pity}, above hard pity "
                    f"{tr.five.hard}. Some wishes may be missing."
                )
            outcome = _resolve_five(st, tr.featured_rule, w, banner, game, inputs, rules)
            st.rows.append(WishRow(w, pity, outcome, st.banner_id))
            n5 = 0
            seen5 = True
            if rules.five_star_resets_four_star_pity:
                n4 = 0
                seen4 = True
        elif w.rank == 4:
            pity = n4 if seen4 else None
            # Without a reset, a 4★ can slip one pull past hard pity when a 5★ took its slot.
            limit = tr.four.hard + (0 if rules.five_star_resets_four_star_pity else 1)
            if pity is not None and pity > limit:
                st.anomalies.append(
                    f"{w.name} ({w.time:%Y-%m-%d}) shows 4★ pity {pity}, above {limit}. "
                    "Some wishes may be missing."
                )
            st.rows.append(WishRow(w, pity, None, st.banner_id))
            n4 = 0
            seen4 = True
        else:
            st.rows.append(WishRow(w, None, None, st.banner_id))

    st.total_pulls = len(wishes)
    st.pity5, st.pity5_exact = n5, seen5
    st.pity4, st.pity4_exact = n4, seen4
    return st


def _resolve_five(
    st: TrackState,
    rule: FeaturedRule,
    w: Wish,
    banner: Banner | None,
    game: GameData,
    inputs: EngineInputs,
    rules: GachaRules,
) -> Outcome:
    """Classify a 5★ and update guarantee / Radiance / fate state in place."""
    if rule is FeaturedRule.NONE:
        return Outcome.NONE
    if rule is FeaturedRule.FIFTY_FIFTY:
        return _resolve_fifty_fifty(st, w, banner, game, rules)
    return _resolve_targeted(st, rule, w, banner, game, inputs, rules)


def is_off_banner(w: Wish, banner: Banner | None, game: GameData) -> bool:
    """A lost 50/50 (or 75/25): a standard-pool 5★ that the banner didn't feature.

    The standard pool (with join dates) is the primary signal because it doesn't depend on
    banner timing; the banner's featured list covers a standard item that is featured.
    """
    if not game.is_standard_five(w.name, w.time):
        return False
    return not (banner is not None and w.name in banner.featured5)


def _resolve_fifty_fifty(
    st: TrackState, w: Wish, banner: Banner | None, game: GameData, rules: GachaRules
) -> Outcome:
    lost = is_off_banner(w, banner, game)
    if banner is not None and not lost and banner.featured5 and w.name not in banner.featured5:
        st.anomalies.append(
            f"{w.name} ({w.time:%Y-%m-%d}) isn't featured on {banner.id} and isn't in the "
            "standard pool. Check the banner data."
        )
    rad = rules.radiance
    live = rad is not None and st.radiance is not None and w.time >= rad.active_from
    before = st.guarantee

    if before is Tri.YES:
        if lost:
            st.anomalies.append(
                f"{w.name} ({w.time:%Y-%m-%d}) is a standard 5★ but the pull was guaranteed. "
                "Check the standard-pool data."
            )
            return Outcome.LOST
        st.guarantee = Tri.NO
        return Outcome.GUARANTEED  # guaranteed pulls leave the Radiance counter alone

    if lost:
        st.guarantee = Tri.YES
        if live:
            nxt = {rad.after_loss(c) for c in st.radiance} - {None}
            if not nxt:
                st.anomalies.append(
                    f"{w.name} ({w.time:%Y-%m-%d}): a lost 50/50 where Capturing Radiance "
                    "should have been guaranteed. The Radiance counter is now unknown."
                )
                nxt = set(range(rad.max_counter + 1))
            st.radiance = frozenset(nxt)
        return Outcome.LOST

    st.guarantee = Tri.NO
    if before is Tri.NO:
        if live:
            st.radiance = frozenset(rad.after_observed_win(c) for c in st.radiance)
        return Outcome.WON

    # Featured with an unknown guarantee: a won 50/50 or a guaranteed pull.
    if live:
        st.radiance = st.radiance | {rad.after_observed_win(c) for c in st.radiance}
    return Outcome.FEATURED


def _resolve_targeted(
    st: TrackState,
    rule: FeaturedRule,
    w: Wish,
    banner: Banner | None,
    game: GameData,
    inputs: EngineInputs,
    rules: GachaRules,
) -> Outcome:
    """Weapon (Epitomized Path) and Chronicled (Chronicled Path) banners."""
    tr = rules.tracks[st.track]
    fmax = tr.fate_points_max
    target = inputs.targets.get(banner.id) if banner else None
    banked = st.fate_points is not None and st.fate_points >= fmax
    # Chronicled has no standard pool: every 5★ comes from the banner's own list.
    is_standard = rule is FeaturedRule.EPITOMIZED and is_off_banner(w, banner, game)

    unexpected = banner is not None and banner.featured5 and w.name not in banner.featured5
    if unexpected and not is_standard:
        st.anomalies.append(
            f"{w.name} ({w.time:%Y-%m-%d}) isn't in the standard pool or the banner's items "
            f"({banner.id}). Check the game data."
        )

    if target is None:
        # Without the chosen target we can't follow fate points.
        st.fate_points = None
        if is_standard:
            st.guarantee = Tri.YES
            return Outcome.LOST
        st.guarantee = Tri.NO
        return Outcome.FEATURED

    if w.name == target:
        st.fate_points = 0
        st.guarantee = Tri.NO
        return Outcome.GUARANTEED if banked else Outcome.TARGET

    if banked:
        st.anomalies.append(
            f"{w.name} ({w.time:%Y-%m-%d}) isn't the chosen target although a fate point was "
            "banked. Was the target changed mid-banner?"
        )
    st.guarantee = Tri.YES if is_standard else Tri.NO
    st.fate_points = _add_fate_point(st.fate_points, fmax)
    return Outcome.LOST if is_standard else Outcome.OFF_TARGET


def _add_fate_point(current: int | None, fmax: int) -> int | None:
    if current is not None:
        return min(fmax, current + 1)
    # Unknown + 1 is still known when the cap is 1.
    return fmax if fmax == 1 else None
