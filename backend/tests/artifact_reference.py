"""The artifact rating, value, optimizer and verdicts exactly as they were before the
speed-up (commit 08ddb4f), kept as a reference: tests check that the fast versions in
app/recommend give the same answers.
"""

from __future__ import annotations

from typing import Any

from app.recommend.artifacts import (
    AVERAGE_ROLL,
    GRADES,
    MAIN_SLOTS,
    MAX_LEVEL,
    MAX_ROLL,
    MIN_GAIN,
    RARITY_SCALE,
    ROLLS_AT_MAX,
    SLOTS,
    UPGRADE_EVERY,
    Piece,
    Rating,
    set_bonus,
    weights,
)
from app.recommend.build import Profile


def rate(piece: Piece, profile: Profile, w: dict[str, float] | None = None) -> Rating:
    w = w or weights(profile)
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
    projected = rolls + left * per_upgrade * AVERAGE_ROLL * scale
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


def piece_value(piece: Piece, profile: Profile, w: dict[str, float]) -> float:
    """What a piece is worth to this wearer, in rolls (0 if the main stat is wrong)."""
    r = rate(piece, profile, w)
    if not r.main_ok:
        return 0.0
    # The main stat itself: worth more on a rarer piece. Even at +0 it gives about a third
    # of its final value, and levelling it is cheap.
    main = MAX_LEVEL.get(piece.rarity, 20)
    main_part = 3.0 * RARITY_SCALE.get(piece.rarity, 0.4) * (0.3 + 0.7 * min(1, piece.level / main))
    return r.projected + main_part


def optimize(
    characters: list[tuple[str, Profile]], pieces: list[Piece], rounds: int = 60
) -> dict[str, dict[int, Piece]]:
    """Who should wear what. Starts from what everyone wears now and makes one move at a
    time: take a spare piece, or swap a slot with another character, only when the account
    gains overall. A character's gains count more the higher they are in `characters`
    (most important first), so pieces flow towards the teams you use. Returns the final
    pieces per character.
    """
    names = [n for n, _ in characters]
    prof = dict(characters)
    weight = {n: 1.0 / (1 + 0.15 * i) for i, n in enumerate(names)}
    w = {n: weights(p) for n, p in characters}
    cache: dict[tuple[str, str], float] = {}

    def value(name: str, p: Piece) -> float:
        key = (name, p.id)
        if key not in cache:
            cache[key] = piece_value(p, prof[name], w[name])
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

    for _ in range(rounds):
        best: tuple[float, str, int, Piece, str | None] | None = None
        for name in names:
            mine = wear[name]
            base = total(name, mine)
            for slot in SLOTS:
                old = mine.get(slot)
                for p in shortlist[(name, slot)]:
                    if p not in spare[slot] or not wants(name, p):
                        continue
                    gain = weight[name] * (total(name, {**mine, slot: p}) - base)
                    if gain >= MIN_GAIN * weight[name] and (best is None or gain > best[0]):
                        best = (gain, name, slot, p, None)
                for other in names:
                    theirs = wear[other].get(slot)
                    if other == name or theirs is None or not wants(name, theirs):
                        continue
                    back = {k: v for k, v in wear[other].items() if k != slot}
                    if old is not None:
                        back[slot] = old
                    gain = weight[name] * (total(name, {**mine, slot: theirs}) - base) + weight[
                        other
                    ] * (total(other, back) - total(other, wear[other]))
                    if gain >= MIN_GAIN and (best is None or gain > best[0]):
                        best = (gain, name, slot, theirs, other)
        if best is None:
            break
        _, name, slot, p, other = best
        old = wear[name].get(slot)
        if other is None:
            spare[slot].remove(p)
            if old is not None:
                spare[slot].append(old)
        else:
            if old is not None:
                wear[other][slot] = old
            else:
                wear[other].pop(slot)
        wear[name][slot] = p
    return wear


def verdict(piece: Piece, candidates: list[tuple[str, Profile]]) -> dict[str, Any]:
    """Keep, level or fodder for a piece, and who it suits best."""
    best_name, best_rating = None, None
    for name, profile in candidates:
        r = rate(piece, profile)
        if r.main_ok and (best_rating is None or r.projected > best_rating.projected):
            best_name, best_rating = name, r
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
