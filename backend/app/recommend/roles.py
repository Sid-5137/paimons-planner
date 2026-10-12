"""Character roles: Main DPS, Sub-DPS or Support, with tags (Healer, Shielder, Buffer,
Debuffer, Battery, Lunar/Stellar converter) and the reasons, in plain words.

Our curated profiles and data/roles.yaml (both written by us) decide when they name a role.
Otherwise the signals the game-data generator reads from each kit's own text decide
(items.yaml → kit.roles; see app/gamedata/generate.py: role_facts):
- on the field: an attack infusion, a stance that changes the character's attacks, a kit
  that keeps coming back to their own attacks;
- off the field: coordinated attacks, damage at intervals, a summon that follows the
  active character, damage when teammates act;
- for the team: healing, shields, buffs, enemy RES/DEF shred, Energy for the party.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ROLES = ("dps", "sub_dps", "support")
ROLE_NAME = {"dps": "Main DPS", "sub_dps": "Sub-DPS", "support": "Support"}
TAG_NAME = {
    "healer": "Healer",
    "shielder": "Shielder",
    "buffer": "Buffer",
    "debuffer": "Debuffer",
    "battery": "Battery",
    "converter": "Converter",
    "off_field": "Off-field",
}
# A curated profile's role → (role, tag it implies).
FROM_PROFILE = {
    "dps": ("dps", None),
    "sub_dps": ("sub_dps", None),
    "support": ("support", None),
    "healer": ("support", "healer"),
    "shielder": ("support", "shielder"),
}
SELF_CARE = {
    "Heals the party.": "Has healing in their kit (mostly for themselves).",
    "Shields the party.": "Has a shield in their kit.",
}


@dataclass(frozen=True)
class RoleInfo:
    role: str  # dps | sub_dps | support
    tags: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()
    source: str = "kit"  # kit | ours (a curated profile or data/roles.yaml)

    @property
    def name(self) -> str:
        return ROLE_NAME[self.role]

    def engine_role(self, heals: bool, shields: bool) -> str:
        """The role the team engine reads (dps | sub_dps | support | healer | shielder)."""
        if self.role != "support":
            return self.role
        return "healer" if heals else "shielder" if shields else "support"


@dataclass
class _Read:
    on: int = 0
    off: int = 0
    reasons: list[str] = field(default_factory=list)


def _signals(kit: dict[str, Any], element: str | None) -> tuple[_Read, list[str]]:
    sig = kit.get("roles") or {}
    read = _Read()
    if sig.get("infusion"):
        read.on += 2
        read.reasons.append(
            f"Turns their own attacks into {element} DMG."
            if element
            else "Infuses their own attacks."
        )
    if sig.get("stance"):
        read.on += 1
        read.reasons.append(f"Fights in a stance of their own ({sig['stance']}).")
    focus = int(sig.get("attack_focus") or 0)
    read.on += min(2, focus // 2)
    if focus >= 4:
        read.reasons.append("Their kit is built around their own Normal and Charged Attacks.")
    if sig.get("coordinated"):
        read.off += 2
        read.reasons.append("Attacks alongside whoever is on the field.")
    if sig.get("continuous"):
        read.off += 1
        read.reasons.append("Keeps dealing damage over time (summons, fields or turrets).")
    if sig.get("follows"):
        read.off += 1
        read.reasons.append("Leaves something behind that follows the active character.")
    if sig.get("off_trigger"):
        read.off += 1
        read.reasons.append("Deals damage when teammates act.")
    tags = []
    if kit.get("heals"):
        tags.append("healer")
        read.reasons.append("Heals the party.")
    if kit.get("shields"):
        tags.append("shielder")
        read.reasons.append("Shields the party.")
    if sig.get("buffer"):
        tags.append("buffer")
        read.reasons.append("Raises teammates' damage or stats.")
    if sig.get("debuff"):
        tags.append("debuffer")
        read.reasons.append("Lowers enemies' RES or DEF, or makes them take more damage.")
    if sig.get("battery"):
        tags.append("battery")
        read.reasons.append("Gives teammates Energy.")
    enables = (kit.get("team") or {}).get("enables") or []
    if enables:
        tags.append("converter")
        shown = ", ".join(e.replace("Stellar-Swirl", "Stellar Swirl") for e in enables)
        read.reasons.append(f"Turns on {shown} for the party.")
    return read, tags


def classify(
    kit: dict[str, Any] | None,
    element: str | None = None,
    profile_role: str | None = None,
    ours: dict[str, Any] | None = None,
) -> RoleInfo:
    """`profile_role`: a curated profile's role. `ours`: a data/roles.yaml entry
    ({role, tags}); either one decides the role, and the kit still adds tags and reasons."""
    kit = kit or {}
    read, tags = _signals(kit, element)
    care = "healer" in tags or "shielder" in tags
    helps = len([t for t in tags if t != "converter"])
    if read.on >= 3 and read.on > read.off or read.on >= 2 and read.off == 0 and not care:
        role = "dps"
    elif care and read.on < 3:
        role = "support"
    elif read.off >= 1:
        role = "sub_dps"
    elif helps:
        role = "support"
    elif read.on >= 1:
        role = "dps"
    else:
        role = "sub_dps"
    source = "kit"
    if profile_role in FROM_PROFILE:
        role, implied = FROM_PROFILE[profile_role]
        if implied and implied not in tags:
            tags.insert(0, implied)
        source = "ours"
    if ours:
        role = ours.get("role", role)
        for t in ours.get("tags") or []:
            if t not in tags:
                tags.append(t)
        source = "ours"
    if role != "dps" and read.off and "off_field" not in tags:
        tags.append("off_field")
    if role == "dps":
        # A main damage dealer's heal or shield is nearly always for themselves (Hu Tao,
        # Neuvillette), so it isn't a Healer/Shielder tag.
        tags = [t for t in tags if t not in ("healer", "shielder")]
        read.reasons = [SELF_CARE.get(r, r) for r in read.reasons]
    return RoleInfo(
        role=role, tags=tuple(tags), reasons=tuple(dict.fromkeys(read.reasons)), source=source
    )
