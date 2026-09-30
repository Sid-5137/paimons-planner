"""GOOD import: a player's whole inventory, exported by scanner apps (Inventory Kamera,
Irminsul, …) in the Genshin Open Object Description format.

GOOD names things with PascalCase keys without spaces or punctuation ("KaedeharaKazuha",
"CrimsonWitchOfFlames", "WolfsGravestone"); we match them to game-data names by comparing
lowercase letters and digits only. Nothing in a GOOD file is secret.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from app.recommend.artifacts import Piece
from app.recommend.build import ELEMENTS
from app.sources.common import SourceError

MAX_BYTES = 8 * 1024 * 1024
SLOTS = {"flower": 1, "plume": 2, "sands": 3, "goblet": 4, "circlet": 5}
STATS = {
    "hp": "hp_flat",
    "hp_": "hp_pct",
    "atk": "atk_flat",
    "atk_": "atk_pct",
    "def": "def_flat",
    "def_": "def_pct",
    "eleMas": "elemental_mastery",
    "enerRech_": "energy_recharge",
    "critRate_": "crit_rate",
    "critDMG_": "crit_dmg",
    "heal_": "healing_bonus",
    "physical_dmg_": "physical_dmg",
    **{f"{e}_dmg_": f"{e}_dmg" for e in ELEMENTS},
}
TALENTS = {"auto": "normal", "skill": "skill", "burst": "burst"}


def key_of(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass
class Inventory:
    source: str
    characters: list[dict[str, Any]] = field(default_factory=list)
    weapons: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[Piece] = field(default_factory=list)
    materials: dict[str, int] = field(default_factory=dict)
    unknown: list[str] = field(default_factory=list)  # keys we couldn't match

    def to_json(self) -> str:
        data = asdict(self)
        data["artifacts"] = [asdict(p) for p in self.artifacts]
        return json.dumps(data)

    @classmethod
    def from_json(cls, text: str) -> Inventory:
        data = json.loads(text)
        pieces = [
            Piece(**{**p, "subs": tuple(tuple(s) for s in p["subs"])}) for p in data["artifacts"]
        ]
        return cls(**{**data, "artifacts": pieces})


def _resolver(names: list[str]):
    by_key = {key_of(n): n for n in names}

    def resolve(key: str | None) -> str | None:
        if not key:
            return None
        if key.startswith("Traveler"):  # "Traveler", "TravelerAnemo", …
            return "Traveler"
        return by_key.get(key_of(key))

    return resolve


def parse_good(
    raw: bytes, character_names: list[str], weapon_names: list[str], set_names: list[str]
) -> Inventory:
    if len(raw) > MAX_BYTES:
        raise SourceError("too_large", "That file is too big for a GOOD export (over 8 MB).")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise SourceError(
            "bad_file", "That isn't a JSON file. Export GOOD from your scanner."
        ) from None
    if not isinstance(data, dict) or data.get("format") != "GOOD":
        raise SourceError("not_good", 'That file isn\'t in GOOD format (no "format": "GOOD").')

    who = _resolver(character_names)
    weapon = _resolver(weapon_names)
    artifact_set = _resolver(set_names)
    inv = Inventory(source=str(data.get("source") or "GOOD file"))
    unknown: set[str] = set()

    for c in data.get("characters") or []:
        name = who(c.get("key"))
        if name is None:
            unknown.add(str(c.get("key")))
            continue
        talent = c.get("talent") or {}
        inv.characters.append(
            {
                "name": name,
                "level": int(c.get("level", 1)),
                "constellation": int(c.get("constellation", 0)),
                "ascension": int(c.get("ascension", 0)),
                "talents": {ours: int(talent.get(theirs, 1)) for theirs, ours in TALENTS.items()},
            }
        )

    for w in data.get("weapons") or []:
        name = weapon(w.get("key"))
        if name is None:
            unknown.add(str(w.get("key")))
            continue
        inv.weapons.append(
            {
                "name": name,
                "level": int(w.get("level", 1)),
                "refinement": int(w.get("refinement", 1)),
                "location": who(w.get("location")),
            }
        )

    for i, a in enumerate(data.get("artifacts") or []):
        slot = SLOTS.get(a.get("slotKey"))
        main = STATS.get(a.get("mainStatKey"))
        set_name = artifact_set(a.get("setKey"))
        if slot is None or main is None:
            continue
        if set_name is None:
            unknown.add(str(a.get("setKey")))
            set_name = str(a.get("setKey"))
        subs = tuple(
            (STATS[s["key"]], float(s.get("value", 0)))
            for s in a.get("substats") or []
            if s.get("key") in STATS
        )
        inv.artifacts.append(
            Piece(
                id=f"good:{i}",
                slot=slot,
                set=set_name,
                rarity=int(a.get("rarity", 5)),
                level=int(a.get("level", 0)),
                main=main,
                subs=subs,
                location=who(a.get("location")),
                locked=bool(a.get("lock", False)),
            )
        )

    materials = data.get("materials") or {}
    if isinstance(materials, dict):
        inv.materials = {str(k): int(v) for k, v in materials.items() if isinstance(v, int | float)}
    if not (inv.characters or inv.artifacts):
        raise SourceError("empty", "That GOOD file has no characters or artifacts in it.")
    inv.unknown = sorted(unknown)[:20]
    return inv
