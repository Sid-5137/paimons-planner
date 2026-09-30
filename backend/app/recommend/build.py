"""Build check: grade a character's build and list the fixes that matter most.

Inputs are facts (the character's equipped gear from HoYoLAB, kit facts from game data) and
our own profiles (data/profiles.yaml). Every finding is phrased as an action the player can
take, and carries a penalty that feeds the score.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# --- Stats --------------------------------------------------------------------------------

ELEMENTS = ("pyro", "hydro", "anemo", "electro", "dendro", "cryo", "geo")

STAT_LABEL = {
    "hp_pct": "HP%",
    "atk_pct": "ATK%",
    "def_pct": "DEF%",
    "hp_flat": "flat HP",
    "atk_flat": "flat ATK",
    "def_flat": "flat DEF",
    "elemental_mastery": "Elemental Mastery",
    "energy_recharge": "Energy Recharge",
    "crit_rate": "Crit Rate",
    "crit_dmg": "Crit DMG",
    "healing_bonus": "Healing Bonus",
    "physical_dmg": "Physical DMG",
    **{f"{e}_dmg": f"{e.title()} DMG" for e in ELEMENTS},
}

SCALING_PCT = {"atk": "atk_pct", "hp": "hp_pct", "def": "def_pct", "em": "elemental_mastery"}
SCALING_LABEL = {"atk": "ATK", "hp": "HP", "def": "DEF", "em": "Elemental Mastery"}
SLOT_NAME = {1: "Flower", 2: "Plume", 3: "Sands", 4: "Goblet", 5: "Circlet"}
MAX_ARTIFACT_LEVEL = {5: 20, 4: 16, 3: 12, 2: 4, 1: 4}
_NUM = re.compile(r"-?[\d.]+")


def stat_key(name: str, value: str = "") -> str:
    """HoYoLAB stat name (+ value, to tell HP% from flat HP) → our stat key."""
    n = name.strip().lower()
    pct = "%" in value
    if n in ("hp", "max hp"):
        return "hp_pct" if pct else "hp_flat"
    if n == "atk":
        return "atk_pct" if pct else "atk_flat"
    if n == "def":
        return "def_pct" if pct else "def_flat"
    if n == "elemental mastery":
        return "elemental_mastery"
    if n == "energy recharge":
        return "energy_recharge"
    if n == "crit rate":
        return "crit_rate"
    if n == "crit dmg":
        return "crit_dmg"
    if n == "healing bonus":
        return "healing_bonus"
    for element in ("physical", *ELEMENTS):
        if n.startswith(element) and "dmg" in n:
            return f"{element}_dmg"
    return n.replace(" ", "_")


def number(value: str | None) -> float | None:
    m = _NUM.search(value or "")
    return float(m.group(0)) if m else None


# --- Profiles -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Profile:
    role: str
    scaling: str
    key_talents: tuple[str, ...]
    sands: tuple[str, ...]
    goblet: tuple[str, ...]
    circlet: tuple[str, ...]
    energy_recharge: int
    crit: bool
    sets: tuple[str, ...] = ()
    source: str = "derived"  # curated | derived
    confidence: str = "medium"

    def resolved(self, element: str) -> Profile:
        el = f"{element.lower()}_dmg"

        def fix(stats: tuple[str, ...]) -> tuple[str, ...]:
            return tuple(el if s == "element_dmg" else s for s in stats)

        return Profile(
            role=self.role,
            scaling=self.scaling,
            key_talents=self.key_talents,
            sands=fix(self.sands),
            goblet=fix(self.goblet),
            circlet=fix(self.circlet),
            energy_recharge=self.energy_recharge,
            crit=self.crit,
            sets=self.sets,
            source=self.source,
            confidence=self.confidence,
        )


def profile_from_yaml(data: dict[str, Any]) -> Profile:
    return Profile(
        role=data["role"],
        scaling=data["scaling"],
        key_talents=tuple(data.get("key_talents") or ()),
        sands=tuple(data["sands"]),
        goblet=tuple(data["goblet"]),
        circlet=tuple(data["circlet"]),
        energy_recharge=int(data.get("energy_recharge", 120)),
        crit=bool(data.get("crit", True)),
        sets=tuple(data.get("sets") or ()),
        source="curated",
        confidence=data.get("confidence", "high"),
    )


def energy_target(burst_cost: int | None) -> int:
    cost = burst_cost or 60
    if cost <= 40:
        return 110
    if cost <= 60:
        return 130
    if cost <= 70:
        return 150
    return 160


def derive_profile(kit: dict[str, Any] | None) -> Profile:
    """A sensible default from game-data facts, for characters without a curated profile."""
    kit = kit or {}
    scaling = kit.get("scaling") or "atk"
    heals, shields = bool(kit.get("heals")), bool(kit.get("shields"))
    burst_cost = kit.get("burst_cost")
    role = "shielder" if shields else "healer" if heals and scaling == "hp" else "sub_dps"
    main = SCALING_PCT[scaling]
    sands = [main]
    if (burst_cost or 0) >= 70 or role != "sub_dps":
        sands.append("energy_recharge")
    goblet = ["element_dmg", main] if scaling != "em" else ["elemental_mastery", "element_dmg"]
    if role in ("healer", "shielder"):
        circlet = ["healing_bonus", main] if heals else [main, "crit_rate"]
        crit = False
    elif scaling == "em":
        circlet = ["elemental_mastery", "crit_rate", "crit_dmg"]
        crit = False
    else:
        circlet = ["crit_rate", "crit_dmg"]
        crit = True
    return Profile(
        role=role,
        scaling=scaling,
        key_talents=("skill", "burst"),
        sands=tuple(sands),
        goblet=tuple(goblet),
        circlet=tuple(circlet),
        energy_recharge=energy_target(burst_cost),
        crit=crit,
    )


# --- Progression caps ---------------------------------------------------------------------

# (Adventure Rank needed, level cap it unlocks)
_AR_LEVEL_CAPS = ((50, 90), (40, 80), (35, 70), (30, 60), (25, 50), (15, 40), (0, 20))


def level_cap(adventure_rank: int | None) -> int:
    if adventure_rank is None:
        return 90
    return next(cap for ar, cap in _AR_LEVEL_CAPS if adventure_rank >= ar)


def talent_cap(level: int) -> int:
    """Highest talent level the character's ascension allows (assumes ascended at the cap)."""
    if level > 80:
        return 10
    if level > 70:
        return 8
    if level > 60:
        return 6
    if level > 50:
        return 4
    if level > 40:
        return 2
    return 1


# --- The check ----------------------------------------------------------------------------

PENALTY = {"high": 15, "medium": 8, "low": 4}


@dataclass
class Finding:
    severity: str  # high | medium | low
    area: str  # level | weapon | talents | artifacts | stats
    message: str

    @property
    def penalty(self) -> int:
        return PENALTY[self.severity]


@dataclass
class BuildCheck:
    status: str  # unbuilt | building | built
    score: int
    grade: str
    findings: list[Finding] = field(default_factory=list)
    good: list[str] = field(default_factory=list)


def grade_for(score: int) -> str:
    for threshold, grade in ((90, "S"), (75, "A"), (60, "B"), (40, "C")):
        if score >= threshold:
            return grade
    return "D"


def map_talents(char: dict[str, Any], names: dict[str, str] | None) -> dict[str, int]:
    """HoYoLAB talent list → {normal, skill, burst: level}, by name when we know the names."""
    talents = char.get("talents") or []
    out: dict[str, int] = {}
    if names:
        by_name = {v: k for k, v in names.items() if v}
        for t in talents:
            key = by_name.get(t["name"])
            if key:
                out[key] = t["level"]
    if len(out) < 3 and len(talents) >= 3:
        out.setdefault("normal", talents[0]["level"])
        out.setdefault("skill", talents[1]["level"])
        out.setdefault("burst", talents[-1]["level"])
    return out


def check_build(
    char: dict[str, Any],
    profile: Profile,
    *,
    adventure_rank: int | None = None,
    talent_names: dict[str, str] | None = None,
) -> BuildCheck:
    name = char["name"]
    level = int(char["level"])
    weapon = char["weapon"]
    artifacts = {a["slot"]: a for a in char.get("artifacts") or []}
    findings: list[Finding] = []
    good: list[str] = []

    cap = level_cap(adventure_rank)
    invested = level > 20 or artifacts or weapon["level"] > 20
    if not invested:
        return BuildCheck(
            status="unbuilt",
            score=0,
            grade="-",
            findings=[Finding("low", "level", f"{name} isn't built yet.")],
        )
    if level < 40:
        # Too early to judge gear; the only useful advice is to level them when you use them.
        return BuildCheck(
            status="early",
            score=0,
            grade="-",
            findings=[
                Finding(
                    "low",
                    "level",
                    f"Level {name} (now {level}) once they're in a team you use; "
                    "gear advice starts at level 40.",
                )
            ],
        )

    # Level
    if level < cap:
        gap = cap - level
        sev = "medium" if gap >= 20 else "low" if gap >= 10 else None
        if sev:
            findings.append(Finding(sev, "level", f"Level {name} to {cap} (now {level})."))
    else:
        good.append(f"Level {level} is the most your Adventure Rank allows.")

    # Weapon
    w_gap = level - weapon["level"]
    if weapon.get("rarity", 3) <= 2 and level >= 40:
        findings.append(
            Finding(
                "high",
                "weapon",
                f"Replace {weapon['name']}: any 3★ or better weapon of the same type "
                "is a big step up.",
            )
        )
    elif w_gap >= 20:
        findings.append(
            Finding("high", "weapon", f"Level {weapon['name']} to {level} (now {weapon['level']}).")
        )
    elif w_gap >= 10:
        findings.append(
            Finding(
                "medium", "weapon", f"Level {weapon['name']} to {level} (now {weapon['level']})."
            )
        )

    # Talents
    t_cap = talent_cap(level)
    levels = map_talents(char, talent_names)
    labels = {"normal": "Normal Attack", "skill": "Elemental Skill", "burst": "Elemental Burst"}
    behind = [
        f"{labels[t]} {levels[t]}→{t_cap}"
        for t in profile.key_talents
        if t in levels and levels[t] < t_cap - 1
    ]
    if behind:
        findings.append(Finding("medium", "talents", f"Raise talents: {', '.join(behind)}."))

    # Artifacts
    missing = [SLOT_NAME[s] for s in range(1, 6) if s not in artifacts]
    if missing and level >= 30:
        sev = "high" if len(missing) >= 3 else "medium"
        findings.append(
            Finding(sev, "artifacts", f"Equip artifacts in the empty slots: {', '.join(missing)}.")
        )
    if level >= 50:
        share = 1.0 if level >= 80 else 0.8 if level >= 70 else 0.6
        low = [
            SLOT_NAME[s]
            for s, a in sorted(artifacts.items())
            if a["level"] < int(MAX_ARTIFACT_LEVEL.get(a["rarity"], 20) * share)
        ]
        if low:
            findings.append(
                Finding(
                    "medium" if len(low) >= 3 else "low",
                    "artifacts",
                    f"Level up artifacts: {', '.join(low)}.",
                )
            )
    if level >= 40:
        for slot, allowed in ((3, profile.sands), (4, profile.goblet), (5, profile.circlet)):
            a = artifacts.get(slot)
            if a is None:
                continue
            key = stat_key(a["main_stat"]["name"], a["main_stat"]["value"])
            if key not in allowed:
                wants = " or ".join(STAT_LABEL.get(s, s) for s in allowed[:3])
                findings.append(
                    Finding(
                        "medium",
                        "artifacts",
                        f"{SLOT_NAME[slot]} has {STAT_LABEL.get(key, key)}; {name} wants {wants}.",
                    )
                )
    sets: dict[str, int] = {}
    for a in artifacts.values():
        sets[a["set"]] = sets.get(a["set"], 0) + 1
    if len(artifacts) == 5 and level >= 60 and max(sets.values(), default=0) < 2:
        hint = f" Good sets: {', '.join(profile.sets[:2])}." if profile.sets else ""
        findings.append(
            Finding("low", "artifacts", f"No set bonus is active; use 2+2 or a 4-piece set.{hint}")
        )

    # Final stats
    stats = {stat_key(k, v): number(v) for k, v in (char.get("stats") or {}).items()}
    if level >= 60 and len(artifacts) == 5:
        er = stats.get("energy_recharge")
        if er is not None and er < profile.energy_recharge - 20:
            findings.append(
                Finding(
                    "medium",
                    "stats",
                    f"Energy Recharge is {er:.0f}%; aim for about {profile.energy_recharge}% "
                    "so the burst is ready each rotation.",
                )
            )
        cr, cd = stats.get("crit_rate"), stats.get("crit_dmg")
        if profile.crit and cr and cd:
            if cr > 80:
                findings.append(
                    Finding(
                        "low",
                        "stats",
                        f"Crit Rate {cr:.0f}% is past useful; trade some for Crit DMG.",
                    )
                )
            elif cd / cr < 1.4:
                findings.append(
                    Finding(
                        "low",
                        "stats",
                        f"Crit Rate {cr:.0f}% / Crit DMG {cd:.0f}% is lopsided; "
                        "about 1:2 hits hardest.",
                    )
                )
            elif level >= 70 and cr >= 50 and cd >= 100:
                good.append(f"Crit {cr:.0f}% / {cd:.0f}% is solid.")

    score = max(0, 100 - sum(f.penalty for f in findings))
    findings.sort(key=lambda f: -f.penalty)
    return BuildCheck(
        status="built" if score >= 75 and level >= 70 else "building",
        score=score,
        grade=grade_for(score),
        findings=findings,
        good=good,
    )


# --- Account-wide next steps --------------------------------------------------------------


def importance(char: dict[str, Any]) -> float:
    """How much an upgrade on this character is worth: favour your most-used, strongest units."""
    level = int(char["level"])
    arts = len(char.get("artifacts") or [])
    return level + 8 * (char.get("rarity", 4) == 5) + 2 * arts + 2 * char.get("constellation", 0)


def next_steps(
    checked: list[tuple[dict[str, Any], BuildCheck]], limit: int = 6
) -> list[dict[str, Any]]:
    """The most valuable fixes across the account, one line each."""
    ranked = []
    for char, check in checked:
        if check.status in ("unbuilt", "early"):
            continue
        for f in check.findings:
            if f.severity == "low":
                continue
            ranked.append((f.penalty * importance(char), char, f))
    ranked.sort(key=lambda r: -r[0])
    out, seen = [], set()
    for _, char, f in ranked:
        key = (char["name"], f.area)
        if key in seen:
            continue
        seen.add(key)
        out.append({"character": char["name"], "area": f.area, "message": f.message})
        if len(out) >= limit:
            break
    return out


# --- Investment: how strong a character is right now -------------------------------------

WEAPON_RARITY_WEIGHT = {5: 1.0, 4: 0.85, 3: 0.65, 2: 0.35, 1: 0.25}
ARTIFACT_RARITY_WEIGHT = {5: 1.0, 4: 0.8, 3: 0.55, 2: 0.3, 1: 0.2}
KIT_WEIGHT = {5: 1.0, 4: 0.93}  # at equal investment, 5★ kits usually hit harder
# The Traveler is listed as 5★ but their kit and constellations are 4★-strength.
KIT_RARITY = {"Traveler": 4}
CONSTELLATION_BONUS = {5: 0.03, 4: 0.02}
MAX_CONSTELLATION_BONUS = 0.12
# Shares of the total. Artifacts and level dominate, as they do in the game.
W_LEVEL, W_WEAPON, W_TALENTS, W_ARTIFACTS, W_QUALITY = 0.40, 0.15, 0.12, 0.23, 0.10


def _combine(rarity: int, constellation: int, parts: tuple[float, ...]) -> float:
    level, weapon, talents, artifacts, quality = parts
    base = (
        W_LEVEL * level
        + W_WEAPON * weapon
        + W_TALENTS * talents
        + W_ARTIFACTS * artifacts
        + W_QUALITY * quality
    )
    cons = min(MAX_CONSTELLATION_BONUS, constellation * CONSTELLATION_BONUS.get(rarity, 0.02))
    return round(min(1.0, KIT_WEIGHT.get(rarity, 0.9) * base + cons), 3)


def kit_rarity(name: str, rarity: int) -> int:
    return KIT_RARITY.get(name, rarity)


def _level_part(level: int) -> float:
    return max(0.0, (level - 1) / 89) ** 1.1


def investment(
    char: dict[str, Any],
    profile: Profile,
    check: BuildCheck,
    talent_names: dict[str, str] | None = None,
) -> float:
    """0..1: everything put into a character, counted.

    Level, weapon (level × rarity × refinement), key talents, artifacts (rarity × how far
    they're levelled), build quality from the check (main stats, set, ER, crit balance),
    constellations, and a small edge for 5★ kits. Unbuilt characters are 0.
    """
    if check.status == "unbuilt":
        return 0.0
    weapon = char.get("weapon") or {}
    weapon_part = min(
        1.0,
        weapon.get("level", 1)
        / 90
        * WEAPON_RARITY_WEIGHT.get(weapon.get("rarity", 3), 0.5)
        * (1 + 0.03 * (weapon.get("refinement", 1) - 1)),
    )
    talents = map_talents(char, talent_names)
    keys = profile.key_talents or ("skill", "burst")
    talent_part = sum((min(talents.get(k, 1), 10) - 1) / 9 for k in keys) / len(keys)
    artifact_part = (
        sum(
            ARTIFACT_RARITY_WEIGHT.get(a["rarity"], 0.3)
            * (0.25 + 0.75 * a["level"] / MAX_ARTIFACT_LEVEL.get(a["rarity"], 20))
            for a in (char.get("artifacts") or [])[:5]
        )
        / 5
    )
    quality = check.score / 100 if check.grade != "-" else 0.5
    return _combine(
        kit_rarity(char["name"], int(char.get("rarity", 4))),
        int(char.get("constellation", 0)),
        (_level_part(int(char["level"])), weapon_part, talent_part, artifact_part, quality),
    )


def potential(rarity: int, constellation: int, level: int) -> float:
    """What a character would be worth built well at `level` (e.g. your Adventure Rank's cap):
    a 4★ weapon at the same level, key talents two below the cap, five 5★ artifacts at +16
    and good main stats. Used for "if everyone were built" and for characters you don't own."""
    talents = max(1, talent_cap(level) - 2)
    return _combine(
        rarity,
        constellation,
        (_level_part(level), level / 90 * 0.85, (talents - 1) / 9, 0.25 + 0.75 * 0.8, 0.85),
    )
