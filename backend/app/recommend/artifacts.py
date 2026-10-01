"""Artifact rating, keep/fodder verdicts and "who should wear what". Our own method:

- Every substat is measured in rolls: its value divided by the biggest single 5★ roll of
  that stat (a 4★ piece's rolls are smaller, so they count less on their own).
- Each stat gets a weight for the wearer, from their profile (what they scale on, crit,
  how much Energy Recharge they want).
- A piece's rating is its weighted rolls, plus (for pieces not yet at max level) the rolls
  its remaining upgrades should add on average. A great 5★ +20 piece has about 7 useful
  rolls; a perfect one 9.
- Sands, Goblet and Circlet must also have a main stat the wearer wants.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from app.recommend.build import SCALING_PCT, Profile, number, stat_key

# The largest single roll of each substat on a 5★ artifact.
MAX_ROLL = {
    "hp_flat": 298.75,
    "atk_flat": 19.45,
    "def_flat": 23.15,
    "hp_pct": 5.83,
    "atk_pct": 5.83,
    "def_pct": 7.29,
    "elemental_mastery": 23.31,
    "energy_recharge": 6.48,
    "crit_rate": 3.89,
    "crit_dmg": 7.77,
}
AVERAGE_ROLL = 0.85  # an average roll is 85% of the largest
UPGRADE_EVERY = 4  # an upgrade roll every 4 levels
MAX_LEVEL = {5: 20, 4: 16, 3: 12, 2: 4, 1: 4}
SLOTS = (1, 2, 3, 4, 5)
SLOT_NAME = {1: "Flower", 2: "Plume", 3: "Sands", 4: "Goblet", 5: "Circlet"}
MAIN_SLOTS = {3: "sands", 4: "goblet", 5: "circlet"}
# Rating thresholds in projected useful rolls at max level.
GRADES = ((6.5, "S"), (5.0, "A"), (3.5, "B"), (2.0, "C"))
SET_4PC = 5.0  # the wearer's preferred 4-piece set, in rolls
SET_2PC = 1.5  # any 2-piece set bonus
RARITY_SCALE = {5: 1.0, 4: 0.8, 3: 0.6, 2: 0.4, 1: 0.2}
# Substat rolls on a fully levelled piece (initial substats + upgrades), for grading.
ROLLS_AT_MAX = {5: 8.5, 4: 7.0, 3: 4.5, 2: 2.0, 1: 1.0}
MIN_GAIN = 1.0  # rolls; smaller improvements aren't worth moving a piece


def weights(profile: Profile) -> dict[str, float]:
    """How much one roll of each substat helps this character (0 to 1)."""
    w = {k: 0.0 for k in MAX_ROLL}
    main = SCALING_PCT.get(profile.scaling, "atk_pct")
    w[main] = 1.0
    flat = {"atk_pct": "atk_flat", "hp_pct": "hp_flat", "def_pct": "def_flat"}.get(main)
    if flat:
        w[flat] = 0.3
    if profile.crit:
        w["crit_rate"] = w["crit_dmg"] = 1.0
    w["energy_recharge"] = (
        0.8 if profile.energy_recharge >= 160 else 0.6 if profile.energy_recharge >= 130 else 0.35
    )
    if main != "elemental_mastery":
        w["elemental_mastery"] = max(w["elemental_mastery"], 0.3)
    if profile.role in ("healer", "shielder") and not profile.crit:
        w[main] = 1.0
    return w


@dataclass(frozen=True)
class Piece:
    """One artifact, normalised from HoYoLAB or a GOOD file."""

    id: str
    slot: int
    set: str
    rarity: int
    level: int
    main: str  # stat key
    subs: tuple[tuple[str, float], ...]  # (stat key, value)
    location: str | None = None  # who wears it now
    locked: bool = False


def from_hoyolab(a: dict[str, Any], owner: str) -> Piece:
    main = a["main_stat"]
    subs = tuple(
        (stat_key(s["name"], s["value"]), number(s["value"]) or 0.0) for s in a.get("sub_stats", [])
    )
    return Piece(
        id=f"{owner}:{a['slot']}",
        slot=int(a["slot"]),
        set=a.get("set") or "",
        rarity=int(a.get("rarity", 5)),
        level=int(a.get("level", 0)),
        main=stat_key(main["name"], main["value"]),
        subs=subs,
        location=owner,
    )


@dataclass
class Rating:
    rolls: float  # weighted useful rolls now
    projected: float  # expected at max level
    grade: str  # roll quality for the piece's rarity (a lucky 4★ can be an A)
    main_ok: bool
    useful: list[str] = field(default_factory=list)  # useful substats, best first


def _project(piece: Piece, w: dict[str, float]) -> tuple[list[tuple[str, float]], float, float]:
    """(weighted substat rolls best first, their sum, the sum expected at max level)."""
    parts = sorted(
        ((k, w.get(k, 0.0) * v / MAX_ROLL[k]) for k, v in piece.subs if k in MAX_ROLL),
        key=lambda kv: -kv[1],
    )
    rolls = sum(p for _, p in parts)
    max_level = MAX_LEVEL.get(piece.rarity, 20)
    left = max(0, max_level - piece.level) // UPGRADE_EVERY
    # A piece below 4 substats gains the 4th on its first upgrade; either way each upgrade
    # lands on one of the 4 substats at random.
    keys = [k for k, _ in piece.subs][:4]
    per_upgrade = (sum(w.get(k, 0.0) for k in keys) + 0.3 * (4 - len(keys))) / 4
    scale = RARITY_SCALE.get(piece.rarity, 0.4)
    return parts, rolls, rolls + left * per_upgrade * AVERAGE_ROLL * scale


def rate(piece: Piece, profile: Profile, w: dict[str, float] | None = None) -> Rating:
    w = w or weights(profile)
    parts, rolls, projected = _project(piece, w)
    scale = RARITY_SCALE.get(piece.rarity, 0.4)
    slot_key = MAIN_SLOTS.get(piece.slot)
    main_ok = slot_key is None or piece.main in getattr(profile, slot_key)
    # Lower-rarity pieces have fewer and smaller rolls; grade them against their own best.
    quality = projected / scale / (ROLLS_AT_MAX[piece.rarity] / ROLLS_AT_MAX[5])
    grade = next((g for t, g in GRADES if quality >= t), "D")
    if not main_ok:
        grade = "D"
    return Rating(
        rolls=round(rolls, 2),
        projected=round(projected, 2),
        grade=grade,
        main_ok=main_ok,
        useful=[k for k, p in parts if p > 0.15],
    )


def _wrong_main(piece: Piece, profile: Profile) -> bool:
    """True when rating this piece for this wearer would find a main stat they don't want
    (checked up front: most pieces in a bag don't suit a given character, so this skips
    rating them). Unusual rarities still go through `rate`, which rejects them as before."""
    slot_key = MAIN_SLOTS.get(piece.slot)
    return (
        slot_key is not None
        and piece.rarity in ROLLS_AT_MAX
        and piece.main not in getattr(profile, slot_key)
    )


def same_weights(characters: list[tuple[str, Profile]]) -> dict[str, dict[str, float]]:
    """Each character's `weights`; characters who weigh substats alike share one dict, so
    `projections` keyed by it are shared too."""
    shared: dict[tuple, dict[str, float]] = {}
    out = {}
    for name, profile in characters:
        w = weights(profile)
        out[name] = shared.setdefault(tuple(w.items()), w)
    return out


def _projected(piece: Piece, w: dict[str, float], projections: dict | None) -> float:
    """rate(piece, …, w).projected, for a rarity rate() accepts. `projections` keeps the
    answers by piece and weights object (both must stay alive while it's in use)."""
    if projections is None:
        return round(_project(piece, w)[2], 2)
    key = (id(piece), id(w))
    projected = projections.get(key)
    if projected is None:
        projected = projections[key] = round(_project(piece, w)[2], 2)
    return projected


def piece_value(
    piece: Piece, profile: Profile, w: dict[str, float], projections: dict | None = None
) -> float:
    """What a piece is worth to this wearer, in rolls (0 if the main stat is wrong)."""
    if _wrong_main(piece, profile):
        return 0.0
    if piece.rarity in ROLLS_AT_MAX:
        projected = _projected(piece, w, projections)  # the main stat is wanted
    else:
        r = rate(piece, profile, w)  # an unusual rarity: rate() rejects it, as it always has
        if not r.main_ok:
            return 0.0
        projected = r.projected
    # The main stat itself: worth more on a rarer piece. Even at +0 it gives about a third
    # of its final value, and levelling it is cheap.
    main = MAX_LEVEL.get(piece.rarity, 20)
    main_part = 3.0 * RARITY_SCALE.get(piece.rarity, 0.4) * (0.3 + 0.7 * min(1, piece.level / main))
    return projected + main_part


def set_bonus(pieces: list[Piece], profile: Profile) -> float:
    counts: dict[str, int] = {}
    for p in pieces:
        counts[p.set] = counts.get(p.set, 0) + 1
    preferred = profile.sets[0] if profile.sets else None
    bonus = 0.0
    for name, n in counts.items():
        if n >= 4 and name == preferred:
            bonus += SET_4PC
        elif n >= 2:
            bonus += SET_2PC
    return bonus


def optimize(
    characters: list[tuple[str, Profile]], pieces: list[Piece], rounds: int = 60
) -> dict[str, dict[int, Piece]]:
    """Who should wear what. Starts from what everyone wears now and makes one move at a
    time: take a spare piece, or swap a slot with another character, only when the account
    gains overall. A character's gains count more the higher they are in `characters`
    (most important first), so pieces flow towards the teams you use. Returns the final
    pieces per character.

    A move only changes one or two characters, so each round reuses the gains worked out
    for everyone else (keyed by how many times each character's pieces have changed).
    """
    names = [n for n, _ in characters]
    prof = dict(characters)
    weight = {n: 1.0 / (1 + 0.15 * i) for i, n in enumerate(names)}
    w = same_weights(characters)
    cache: dict[tuple[str, str], float] = {}
    projections: dict = {}

    def value(name: str, p: Piece) -> float:
        key = (name, p.id)
        if key not in cache:
            cache[key] = piece_value(p, prof[name], w[name], projections)
        return cache[key]

    def wants(name: str, p: Piece) -> bool:
        """Never hand someone a piece whose main stat they don't want."""
        slot_key = MAIN_SLOTS.get(p.slot)
        return slot_key is None or p.main in getattr(prof[name], slot_key)

    def total(name: str, worn: dict[int, Piece]) -> float:
        return sum(value(name, p) for p in worn.values()) + set_bonus(
            list(worn.values()), prof[name]
        )

    wear: dict[str, dict[int, Piece]] = {n: {} for n in names}
    spare: dict[int, list[Piece]] = {s: [] for s in SLOTS}
    for p in pieces:
        if p.location in wear and p.slot not in wear[p.location]:
            wear[p.location][p.slot] = p
        else:
            spare[p.slot].append(p)  # unequipped, or worn by someone we aren't dressing
    # Only the best few spare pieces per slot and character are worth trying.
    shortlist = {
        (n, s): sorted(spare[s], key=lambda p, n=n: -value(n, p))[:12] for n in names for s in SLOTS
    }
    # What's in the bag, counted by equality (as `p in spare[slot]` would test it) but
    # without comparing pieces field by field on every look-up.
    same: dict[Piece, int] = {}
    kind = {id(p): same.setdefault(p, len(same)) for p in pieces}
    bag = {s: Counter(kind[id(p)] for p in spare[s]) for s in SLOTS}
    changed = dict.fromkeys(names, 0)  # moves that touched each character so far
    gains: dict[tuple, float] = {}
    bases: dict[tuple[str, int], float] = {}

    for _ in range(rounds):
        best: tuple[float, str, int, Piece, str | None] | None = None
        for name in names:
            mine = wear[name]
            version = changed[name]
            base = bases.get((name, version))
            if base is None:
                base = bases[(name, version)] = total(name, mine)
            for slot in SLOTS:
                old = mine.get(slot)
                for p in shortlist[(name, slot)]:
                    if not bag[slot][kind[id(p)]] or not wants(name, p):
                        continue
                    key = (name, slot, id(p), version)
                    gain = gains.get(key)
                    if gain is None:
                        gain = gains[key] = weight[name] * (total(name, {**mine, slot: p}) - base)
                    if gain >= MIN_GAIN * weight[name] and (best is None or gain > best[0]):
                        best = (gain, name, slot, p, None)
                for other in names:
                    theirs = wear[other].get(slot)
                    if other == name or theirs is None or not wants(name, theirs):
                        continue
                    key = (name, slot, other, version, changed[other])
                    gain = gains.get(key)
                    if gain is None:
                        back = {k: v for k, v in wear[other].items() if k != slot}
                        if old is not None:
                            back[slot] = old
                        gain = gains[key] = weight[name] * (
                            total(name, {**mine, slot: theirs}) - base
                        ) + weight[other] * (total(other, back) - total(other, wear[other]))
                    if gain >= MIN_GAIN and (best is None or gain > best[0]):
                        best = (gain, name, slot, theirs, other)
        if best is None:
            break
        _, name, slot, p, other = best
        old = wear[name].get(slot)
        if other is None:
            bag[slot][kind[id(p)]] -= 1
            if old is not None:
                bag[slot][kind[id(old)]] += 1
        else:
            if old is not None:
                wear[other][slot] = old
            else:
                wear[other].pop(slot)
            changed[other] += 1
        wear[name][slot] = p
        changed[name] += 1
    return wear


def verdict(
    piece: Piece,
    candidates: list[tuple[str, Profile]],
    weights_by_name: dict[str, dict[str, float]] | None = None,
    projections: dict | None = None,
) -> dict[str, Any]:
    """Keep, level or fodder for a piece, and who it suits best. When judging many pieces,
    pass each candidate's weights (`same_weights`) and one `projections` dict, so shared
    work is done once; only the best candidate gets a full rating."""
    best: tuple[str, Profile, dict[str, float] | None, float] | None = None
    for name, profile in candidates:
        if _wrong_main(piece, profile):
            continue  # its rating would have main_ok False
        w = weights_by_name.get(name) if weights_by_name else None
        if piece.rarity not in ROLLS_AT_MAX:
            rate(piece, profile, w)  # rejects the unusual rarity, as it always has
        projected = _projected(piece, w or weights(profile), projections)
        if best is None or projected > best[3]:
            best = (name, profile, w, projected)
    best_name, best_rating = (best[0], rate(piece, best[1], best[2])) if best else (None, None)
    if best_rating is None:
        return {
            "verdict": "fodder",
            "for": None,
            "grade": "D",
            "why": "No one you use wants this main stat.",
        }
    max_level = MAX_LEVEL.get(piece.rarity, 20)
    if piece.rarity < 5:
        return {
            "verdict": "fodder",
            "for": best_name,
            "grade": best_rating.grade,
            "why": "Below 5★: use it to level better pieces.",
        }
    if best_rating.grade in ("S", "A"):
        kind = "keep" if piece.level >= max_level else "level"
        why = "Great for" if kind == "keep" else "Level it for"
        return {
            "verdict": kind,
            "for": best_name,
            "grade": best_rating.grade,
            "why": f"{why} {best_name}.",
        }
    if best_rating.grade == "B" and piece.level < 8:
        return {
            "verdict": "level",
            "for": best_name,
            "grade": "B",
            "why": f"Decent start for {best_name}; level to +8 and look again.",
        }
    return {
        "verdict": "fodder",
        "for": best_name,
        "grade": best_rating.grade,
        "why": "Too few useful rolls for anyone you use.",
    }
