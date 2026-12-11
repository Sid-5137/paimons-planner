"""Generate the game-data files (items, banners, farming, endgame, artifact sets) from
upstream sources.

- By hand, into the repo's data/:  uv run python scripts/update_gamedata.py [--only endgame|sets]
- By the app, daily, into backend/var/gamedata/ when upstream changed (services/gamedata.py).

Sources (see docs/research/game-data.md):
- UIGF item dictionary (name → in-game id): https://api.uigf.org/dict/genshin/en.json
- Snap.Metadata community fork (MIT): characters, weapons, banner history, and the
  Spiral Abyss / Imaginarium Theater / Stygian Onslaught schedules
  https://github.com/SnapHutaoRemasteringProject/Snap.Metadata

Snap's banner times are all written as UTC+8. In the game only the version-update start
(phase 1 start) is a worldwide instant; every other banner boundary is server-local
(e.g. 18:00 on each server). We keep the offset on phase-1 starts and drop it elsewhere.
Snap's recent phase-2 start dates are sometimes wrong (they overlap phase 1); an
overlapping phase-2 start is moved to one minute after the phase-1 end.

Hand-maintained corrections live in data/banner_patches.yaml and are applied last.
"""

from __future__ import annotations

import itertools
import json
import logging
import re
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml

REPO = Path(__file__).resolve().parents[3]
DATA = REPO / "data"
HEADERS = {"User-Agent": "PaimonsPlanner-gamedata/0.1 (personal wish tracker)"}
log = logging.getLogger(__name__)
SNAP = "https://raw.githubusercontent.com/SnapHutaoRemasteringProject/Snap.Metadata/main/Genshin/EN"
UIGF_DICT = "https://api.uigf.org/dict/genshin/en.json"
TREE = "https://api.github.com/repos/SnapHutaoRemasteringProject/Snap.Metadata/git/trees/main?recursive=1"

WEAPON_TYPES = {1: "Sword", 10: "Catalyst", 11: "Claymore", 12: "Bow", 13: "Polearm"}
TRAVELERS = {10000005, 10000007}
CJK = range(0x3000, 0x9FFF)


def get_json(client: httpx.Client, url: str):
    for attempt in range(4):
        try:
            r = client.get(url, timeout=30)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))


# Snap FightProperty ids → our stat keys (ascension bonus stats).
FIGHT_PROPS = {
    3: "hp_pct",
    6: "atk_pct",
    9: "def_pct",
    20: "crit_rate",
    22: "crit_dmg",
    23: "energy_recharge",
    26: "healing_bonus",
    28: "elemental_mastery",
    30: "physical_dmg",
    40: "pyro_dmg",
    41: "electro_dmg",
    42: "hydro_dmg",
    43: "dendro_dmg",
    44: "anemo_dmg",
    45: "geo_dmg",
    46: "cryo_dmg",
}
_SKIP_LABEL = (
    "Cost",
    "CD",
    "Duration",
    "Interval",
    "Stamina",
    "Bonus",
    "Limit",
    "Count",
    "Increase",
    "Ratio",
    "Conversion",
    "Reduction",
    "Max",
)


def _scaling_of(fmt: str) -> list[str]:
    """Stats a talent value scales on, from its display format (e.g. '{param1:F1P} Max HP')."""
    found = []
    if "Max HP" in fmt:
        found.append("hp")
    if "DEF" in fmt:
        found.append("def")
    if "Elemental Mastery" in fmt:
        found.append("em")
    if "ATK" in fmt or (not found and "P}" in fmt):
        found.append("atk")
    return found


_TAGS = re.compile(r"<[^>]+>|\{LINK#[^}]*\}|\{/LINK\}")
# Reaction a converter works on → the special reaction it becomes.
_BASE = r"(Electro-Charged|Bloom|Hydro Crystallize|Cryo Swirl|Superconduct)"
_TARGET = r"(Lunar-\w+|Stellar[- ]\w+)"
_CONVERSIONS = (
    # "When a party member triggers an Electro-Charged reaction, it will be converted into ..."
    re.compile(
        rf"triggers? (?:an? )?{_BASE}(?: or (?:a )?{_BASE})?(?: reactions?)?, it "
        rf"(?:will be converted into the|will be changed to a|becomes a) {_TARGET}"
    ),
    # "When a Bloom reaction is triggered by a party member, it will be converted into ..."
    re.compile(
        rf"When an? {_BASE} reaction is triggered by a party member, it will be converted "
        rf"into the {_TARGET}()"
    ),
)
_SPECIAL = re.compile(r"(Lunar-(?:Charged|Bloom|Crystallize)|Stellar Swirl|Stellar-Conduct)")


# Role signals (docs: backend/app/recommend/roles.py turns them into a role). Patterns over
# the character's own Normal Attack, Skill, Burst and first two passives.
_PARTY = re.compile(
    r"party members?|active character|all characters|characters in (?:the|your) party|"
    r"characters within|nearby characters|your characters|other characters",
    re.I,
)
_STAT = re.compile(r"ATK|DEF|DMG|CRIT|Elemental Mastery|Energy Recharge|Bonus|Max HP")
_RAISE = re.compile(r"\b(?:increas\w*|gain\w*|grant\w*|Bonus|elevat\w*)")
_CARE = re.compile(r"\b(?:heal|restore[sd]? HP|regenerat\w* HP|HP will|shield)\b", re.I)
_ELEMENT = r"(?:Pyro|Hydro|Anemo|Electro|Dendro|Cryo|Geo)"
# A character's own attacks turned elemental ("converted to Electro DMG that cannot be
# overridden", "Geo infusion", "infusing her attacks with Cryo"), not a party-wide one
# ("Sword, Claymore, and Polearm-wielding characters… obtain a Hydro Infusion": role_facts
# skips sentences naming characters), a stat swap ("Hydro DMG Bonus… converted to DMG
# Reduction") or an aura on themselves ("infuses Xinyan with Pyro").
_INFUSE = re.compile(
    rf"cannot be overridden|{_ELEMENT} [Ii]nfusion|infus\w* (?:her |his |their )?(?:attacks?|"
    rf"blade|weapon)|infused with {_ELEMENT}|(?:converted|changed|converts?) [^.]{{0,40}}?\b"
    rf"(?:in)?to [^.]{{0,25}}?\b{_ELEMENT} DMG|becomes? {_ELEMENT} DMG"
)
_PARTY_INFUSE = re.compile(r"\bcharacters\b", re.I)
_STANCE = re.compile(
    r"(?:enter(?:s|ing)?|switch(?:es)? (?:it )?to|in|into) (?:the |a |an |her |his )?"
    r"([A-Z][\w'!-]+(?: [A-Z\w'!-]+){0,4}) (?:state|mode)"
)
_GENERIC_STATES = {"Nightsoul's Blessing"}  # every Natlan kit has it: not a stance
_ATTACK = re.compile(r"(?:Normal|Charged|Plunging) Attacks?")
_COORD = re.compile(
    r"Coordinated Attack|active character'?s? (?:Normal |Charged |Plunging )?Attacks? "
    r"(?:will )?(?:hit|trigger)|when (?:your|the) active character (?:hits|deals)"
)
_CONTINUOUS = re.compile(
    r"(?:continuously|at (?:regular )?intervals|periodically|every \d+(?:\.\d+)?s)\b[^.]{0,90}"
    r"(?:deal|dealing|attack|strike|fire|emit|launch)|(?:deal|dealing|attack|strike|fire)s?\b"
    r"[^.]{0,60}(?:continuously|at (?:regular )?intervals|periodically)"
)
_FOLLOW = re.compile(r"follows? (?:the |your )?(?:current )?active character")
_OFF_TRIGGER = re.compile(
    r"when (?:nearby |other )?(?:party members|your (?:active )?character|characters in "
    r"(?:the|your) party|the active character) (?:trigger|deal|hit|use)"
)
_BATTERY = re.compile(
    r"(?:regenerat|restor|recover)\w* [^.]{0,30}Energy[^.]{0,50}(?:party|characters|all)|"
    r"Energy (?:to|for) (?:all|nearby) party|party members? (?:regenerate|recover|restore)s? "
    r"[^.]{0,20}Energy"
)
_DEBUFF = re.compile(
    r"(?:RES|DEF)\b[^.]{0,40}(?:decreased|reduced|lowered|decrease|reduce)|(?:decreas|reduc|"
    r"lower)\w* [^.]{0,40}(?:RES|DEF)\b|DMG taken|take[s]? (?:increased|more) DMG"
)


def _sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+|\n|·", text) if x.strip()]


_EM = re.compile(r"Elemental Mastery")
# Whose Elemental Mastery a buff sentence names: "her", "his", "Lauma's" (but not "the active
# character's" or "party members'"), or "...Elemental Mastery he has" (Kazuha's DMG bonus per
# point of his EM). "their" stays: it's the party members' ("have their EM increased").
_OWN_EM_BEFORE = re.compile(
    r"(?:\b(?:her|his|its)|\b(?!character'|member')\w+'s|point of)\s+$", re.I
)
_OWN_EM_AFTER = re.compile(r"^\s+(?:he|she|they|it)\b", re.I)


def _raises_party_em(sentence: str) -> bool:
    """A party-buff sentence that raises teammates' Elemental Mastery itself (Sucrose,
    Nahida), not a bonus that scales on the character's own EM (Kazuha, Lauma)."""
    for m in _EM.finditer(sentence):
        if not _OWN_EM_BEFORE.search(sentence[: m.start()]) and not _OWN_EM_AFTER.match(
            sentence[m.end() :]
        ):
            return True
    return False


def _field_patterns(name: str) -> tuple[re.Pattern, re.Pattern]:
    """ "… ends when <the character> leaves the field" marks an on-field state (Mizuki's
    Dreamdrifter, Raiden's Musou Isshin); "… even when off-field" marks effects that keep
    working while they're away (Nahida, Xilonen). Only the character themselves counts:
    "when Oz / the Kinetic Energy Scale / a party member leaves the field" doesn't."""
    names = [name, *(t for t in name.split() if len(t) >= 3)]
    who = r"(?:the\s+)?(?:" + "|".join(re.escape(n) for n in names) + r"|she|he|they)"
    on = re.compile(
        rf"\b(?:when|once|if|should)\s+{who}\s+(?:leaves?|leaving)\s+the\s+field|"
        rf"\b(?:when|once|if)\s+{who}\s+is\s+off-field",
        re.I,
    )
    off = re.compile(
        rf"\beven\s+(?:if|when)\s+(?:{who}\s+(?:is|are)\s+)?(?:not\s+on\s+the\s+field|off-field)",
        re.I,
    )
    return on, off


def role_facts(avatar: dict) -> dict:
    """What the kit text says about how the character is played: on the field (attack
    infusion, a stance that changes their attacks, attacks mentioned again and again) or
    off it (coordinated attacks, damage at intervals, a summon following the active
    character), and what it does for the team (buffs, enemy RES/DEF shred, Energy)."""
    depot = avatar.get("SkillDepot") or {}
    skills = depot.get("Skills") or []
    na = _TAGS.sub("", skills[0].get("Description", "")) if skills else ""
    skill = _TAGS.sub("", " ".join(t.get("Description", "") for t in skills[1:]))
    burst = _TAGS.sub("", (depot.get("EnergySkill") or {}).get("Description", ""))
    passives = _TAGS.sub(
        "", " ".join(t.get("Description", "") for t in (depot.get("Inherents") or [])[:2])
    )
    main = f"{skill}\n{burst}"
    own = [s for s in _sentences(f"{na}\n{main}\n{passives}") if not _PARTY.search(s)]
    stances = [
        m.group(1) for m in _STANCE.finditer(f"{na}\n{skill}") if m.group(1) not in _GENERIC_STATES
    ]
    buffs = [
        s
        for s in _sentences(f"{burst}\n{skill}\n{passives}")
        if _PARTY.search(s) and _RAISE.search(s) and _STAT.search(s) and not _CARE.search(s)
    ]
    stays_on, keeps_working = _field_patterns(avatar.get("Name", ""))
    return {
        "on_field": bool(stays_on.search(f"{main}\n{passives}")),
        "keeps_working": bool(keeps_working.search(f"{main}\n{passives}")),
        "infusion": any(
            _INFUSE.search(s) and "Energy" not in s and not _PARTY_INFUSE.search(s) for s in own
        ),
        "stance": stances[0] if stances and _ATTACK.search(f"{na} {skill}") else None,
        "attack_focus": sum(
            1
            for s in _sentences(f"{main}\n{passives}")
            if _ATTACK.search(s) and not _PARTY.search(s)
        ),
        "coordinated": bool(_COORD.search(f"{main} {passives}")),
        "continuous": any(_CONTINUOUS.search(s) for s in _sentences(main)),
        "follows": bool(_FOLLOW.search(main)),
        "off_trigger": bool(_OFF_TRIGGER.search(f"{main} {passives}")),
        "buffer": bool(buffs),
        "em_buffer": any(_raises_party_em(s) for s in buffs),
        "debuff": bool(_DEBUFF.search(f"{main} {passives}")),
        "battery": bool(_BATTERY.search(f"{main} {passives}")),
    }


def team_facts(avatar: dict) -> dict:
    """Party-level mechanics stated in the character's own passive and skill text.

    See docs/research/team-mechanics.md. Only facts; how much they matter is up to
    backend/app/recommend/teams.py.
    """
    depot = avatar.get("SkillDepot") or {}
    parts = [t.get("Description", "") for t in depot.get("Inherents") or []]
    parts += [t.get("Description", "") for t in (depot.get("Skills") or [])]
    parts.append((depot.get("EnergySkill") or {}).get("Description", ""))
    text = _TAGS.sub("", " ".join(parts))
    enables: set[str] = set()
    for pattern in _CONVERSIONS:
        for m in pattern.finditer(text):
            groups = [g for g in m.groups() if g]
            target = next(g for g in groups if g.startswith(("Lunar", "Stellar")))
            if target.startswith("Stellar"):
                # A Stellar converter handles each base reaction it names.
                enables.update(
                    "Stellar-Swirl" if src == "Cryo Swirl" else "Stellar-Conduct"
                    for src in groups
                    if src in ("Cryo Swirl", "Superconduct")
                )
            else:
                enables.add(target)
    if avatar.get("Name") == "Columbina":
        enables.update({"Lunar-Charged", "Lunar-Bloom", "Lunar-Crystallize"})
    mentions: dict[str, int] = {}
    for m in _SPECIAL.finditer(text):
        key = m.group(1).replace("Stellar Swirl", "Stellar-Swirl")
        mentions[key] = mentions.get(key, 0) + 1
    related = sorted(r for r, n in mentions.items() if n >= 2 and r not in enables)
    # Kits released with these reactions (6.0+) depend on them; older kits were only
    # updated to work with them.
    built_for_them = (avatar.get("BeginTime") or "") >= "2025-09-10"
    return {
        "moonsign": "party's Moonsign will increase by 1 level" in text,
        "ascendant_gleam": "Ascendant Gleam" in text,
        "nightsoul": "Nightsoul's Blessing" in text,
        "enables": sorted(enables),
        "wants_reactions": related if built_for_them else [],
        "works_with_reactions": [] if built_for_them else related,
        "hexerei_member": (avatar.get("FetterInfo") or {}).get("Native") == "Hexenzirkel",
        "wants_hexerei": "Hexerei character" in text,
    }


def kit_facts(avatar: dict, promotes: dict[int, dict]) -> dict:
    """Facts derived from game data: what the kit scales on, burst cost, healing, shields."""
    depot = avatar.get("SkillDepot") or {}
    skills = depot.get("Skills") or []
    burst = depot.get("EnergySkill") or {}
    scaling: dict[str, int] = {}
    heals = shields = False
    burst_cost = None
    for part in [*skills[1:2], burst]:
        proud = part.get("Proud") or {}
        params = (proud.get("Parameters") or [{}])[0].get("Parameters") or []
        for desc in proud.get("Descriptions") or []:
            label, _, fmt = desc.partition("|")
            if label.startswith("Energy Cost") and part is burst:
                idx = fmt.find("param")
                if idx >= 0:
                    n = int("".join(ch for ch in fmt[idx + 5 :] if ch.isdigit())[:2] or 0)
                    if 0 < n <= len(params):
                        burst_cost = int(params[n - 1])
                continue
            if any(word in label for word in _SKIP_LABEL):
                continue
            if "Healing" in label or "Regeneration" in label:
                heals = True
            if "Shield" in label and "Absorption" in label:
                shields = True
            if any(w in label for w in ("DMG", "Healing", "Regeneration", "Absorption")):
                for stat in _scaling_of(fmt):
                    scaling[stat] = scaling.get(stat, 0) + 1
    primary = max(scaling, key=scaling.get) if scaling else "atk"
    promote = promotes.get(avatar.get("PromoteId"))
    ascension = None
    if promote:
        for prop in promote.get("AddProperties", []):
            if prop["Type"] in FIGHT_PROPS:
                ascension = FIGHT_PROPS[prop["Type"]]
    return {
        "scaling": primary,
        "scaling_counts": scaling,
        "burst_cost": burst_cost,
        "heals": heals,
        "shields": shields,
        "ascension_stat": ascension,
        "team": team_facts(avatar),
        "roles": role_facts(avatar),
        "talent_names": {
            "normal": skills[0]["Name"] if skills else None,
            "skill": skills[1]["Name"] if len(skills) > 1 else None,
            "burst": burst.get("Name"),
        },
        # Skill ids (Enka reports talent levels by id).
        "talent_ids": {
            "normal": skills[0].get("Id") if skills else None,
            "skill": skills[1].get("Id") if len(skills) > 1 else None,
            "burst": burst.get("Id"),
        },
    }


# Materials. A series' "Rank" tells its region and domain days: talent books start at 13101
# and weapon materials at 15101, three series per region (in region order), and series i
# is farmable on DAY_SLOTS[i % 3] plus Sunday. Checked against the known schedule for
# Mondstadt to Natlan; assumed for newer regions.
TALENT_RANK = 13101
WEAPON_RANK = 15101
DAY_SLOTS = (("Monday", "Thursday"), ("Tuesday", "Friday"), ("Wednesday", "Saturday"))
_GEM_SUFFIX = re.compile(r" (Sliver|Fragment|Chunk|Gemstone)$")
_BOOK_PREFIX = re.compile(r"^(Teachings|Guide|Philosophies) of (the )?")


def series_index(material: dict, first_rank: int) -> int | None:
    rank = material.get("Rank", 0)
    return rank - first_rank if first_rank <= rank < first_rank + 100 else None


def character_materials(ids: list[int], materials: dict[int, dict]) -> dict:
    """A character's farmable materials by role (talent book series, bosses, gem, specialty)."""
    out: dict = {}
    for i in ids or []:
        m = materials.get(i)
        if m is None:
            continue
        kind = m.get("TypeDescription", "")
        book = series_index(m, TALENT_RANK)
        if book is not None:
            out["talent_book"] = _BOOK_PREFIX.sub("", m["Name"])
            out["talent_series"] = book
        elif kind.startswith("Local Specialty"):
            out["specialty"] = m["Name"]
            out["region"] = kind[kind.find("(") + 1 : -1] if "(" in kind else None
        elif kind == "Character Ascension Material":
            out["gem"] = _GEM_SUFFIX.sub("", m["Name"])
        elif kind == "Character Level-Up Material" and m.get("RankLevel") == 5:
            out["weekly_boss"] = m["Name"]
        elif kind == "Character Level-Up Material" and m.get("RankLevel") == 4:
            out["boss"] = m["Name"]
    return out


def weapon_material(ids: list[int], materials: dict[int, dict]) -> int | None:
    for i in ids or []:
        m = materials.get(i)
        if m is not None and series_index(m, WEAPON_RANK) is not None:
            return series_index(m, WEAPON_RANK)
    return None


def farming_schedule(items: list[dict], materials: dict[int, dict]) -> dict:
    """Domain series with their region and weekdays, from the materials and the roster."""

    def first_name(first_rank: int, index: int) -> str | None:
        found = [
            m
            for m in materials.values()
            if m.get("Rank") == first_rank + index and m.get("RankLevel") == 2
        ]
        return min(found, key=lambda m: m["Id"])["Name"] if found else None

    # A series' region: the region most of its characters come from.
    votes: dict[int, dict[str, int]] = {}
    for i in items:
        mats = (i.get("kit") or {}).get("materials") or {}
        if "talent_series" in mats and mats.get("region"):
            group = votes.setdefault(mats["talent_series"] // 3, {})
            group[mats["region"]] = group.get(mats["region"], 0) + 1
    region_of = {g: max(v, key=v.get) for g, v in votes.items()}

    def series(first_rank: int, prefix: bool) -> list[dict]:
        out = []
        for index in range(100):
            name = first_name(first_rank, index)
            if name is None:
                break
            out.append(
                {
                    "index": index,
                    "name": _BOOK_PREFIX.sub("", name) if prefix else name,
                    "item": name,
                    "region": region_of.get(index // 3),
                    "days": [*DAY_SLOTS[index % 3], "Sunday"],
                }
            )
        return out

    return {
        "reset_hour": 4,  # domains switch at 04:00 server time
        "talent_books": series(TALENT_RANK, prefix=True),
        "weapon_materials": series(WEAPON_RANK, prefix=False),
    }


def fetch_items(client: httpx.Client) -> tuple[list[dict], dict[int, dict]]:
    tree = get_json(client, TREE)
    avatar_paths = sorted(
        x["path"] for x in tree["tree"] if x["path"].startswith("Genshin/EN/Avatar/")
    )
    promotes: dict[int, dict] = {}
    for p in get_json(client, f"{SNAP}/AvatarPromote.json"):
        if p["Id"] not in promotes or p["Level"] > promotes[p["Id"]]["Level"]:
            promotes[p["Id"]] = p
    materials = {m["Id"]: m for m in get_json(client, f"{SNAP}/Material.json")}
    items: list[dict] = []
    for i, path in enumerate(avatar_paths, 1):
        a = get_json(client, f"{SNAP}/Avatar/{path.rsplit('/', 1)[1]}")
        if a["Id"] in TRAVELERS:
            continue
        items.append(
            {
                "id": str(a["Id"]),
                "name": a["Name"],
                "kind": "character",
                "rarity": 5 if a["Quality"] in (5, 105) else int(a["Quality"]),
                "element": a.get("FetterInfo", {}).get("VisionBefore"),
                "weapon_type": WEAPON_TYPES.get(a.get("Weapon")),
                "icon": a.get("Icon"),
                "side_icon": a.get("SideIcon"),
                "release": (a.get("BeginTime") or "")[:10] or None,
                "kit": {
                    **kit_facts(a, promotes),
                    "materials": character_materials(a.get("CultivationItems"), materials),
                },
            }
        )
        if i % 20 == 0:
            log.info("  characters: %d/%d", i, len(avatar_paths))
    for w in get_json(client, f"{SNAP}/Weapon.json"):
        if w.get("RankLevel", 0) < 3:
            continue
        items.append(
            {
                "id": str(w["Id"]),
                "name": w["Name"],
                "kind": "weapon",
                "rarity": int(w["RankLevel"]),
                "weapon_type": WEAPON_TYPES.get(w.get("WeaponType")),
                "icon": w.get("Icon"),
                "material_series": weapon_material(w.get("CultivationItems"), materials),
            }
        )
    return items, materials


def _time(value: str, keep_offset: bool) -> str:
    t = datetime.fromisoformat(value)
    if keep_offset:
        return t.isoformat(sep=" ")
    return t.replace(tzinfo=None).isoformat(sep=" ")


def fetch_banners(client: httpx.Client, name_by_id: dict[int, str]) -> list[dict]:
    raw = get_json(client, f"{SNAP}/GachaEvent.json")
    banners: list[dict] = []
    seen: set[str] = set()
    for b in raw:
        gacha_type = str(b["Type"])
        base_id = f"{b['Version']}-{b['Order']}-{gacha_type}"
        banner_id, n = base_id, 2
        while banner_id in seen:
            banner_id, n = f"{base_id}-{n}", n + 1
        seen.add(banner_id)
        name = b.get("Name") or ""
        if any(ord(c) in CJK for c in name):
            name = "Chronicled Wish" if gacha_type == "500" else ""
        banners.append(
            {
                "id": banner_id,
                "gacha_type": gacha_type,
                "version": str(b["Version"]),
                "phase": int(b["Order"]),
                "name": name or None,
                "start": _time(b["From"], keep_offset=int(b["Order"]) == 1),
                "end": _time(b["To"], keep_offset=False),
                "featured5": [name_by_id.get(i, str(i)) for i in b.get("UpOrangeList", [])],
                "featured4": [name_by_id.get(i, str(i)) for i in b.get("UpPurpleList", [])],
            }
        )
    _fix_phase_two_starts(banners)
    return banners


def _fix_phase_two_starts(banners: list[dict]) -> None:
    phase_one_end = {(b["version"], b["gacha_type"]): b["end"] for b in banners if b["phase"] == 1}
    for b in banners:
        if b["phase"] != 2:
            continue
        end1 = phase_one_end.get((b["version"], b["gacha_type"]))
        if end1 is None:
            continue
        end = datetime.fromisoformat(end1)
        if datetime.fromisoformat(b["start"]) > end:
            continue  # no overlap (early versions had real gaps between phases)
        expected = (end.replace(second=0) + timedelta(minutes=1)).isoformat(sep=" ")
        if b["start"] != expected:
            log.info("  fixed phase-2 start %s: %s -> %s", b["id"], b["start"], expected)
            b["start"] = expected


def apply_patches(banners: list[dict], source_dir: Path) -> list[dict]:
    path = source_dir / "banner_patches.yaml"
    if not path.exists():
        return banners
    patches = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    by_id = {b["id"]: b for b in banners}
    for b in patches.get("add", []) or []:
        by_id[b["id"]] = {**b, "start": str(b["start"]), "end": str(b["end"])}
    for banner_id, changes in (patches.get("override", {}) or {}).items():
        if banner_id in by_id:
            by_id[banner_id].update(changes)
    for banner_id in patches.get("remove", []) or []:
        by_id.pop(banner_id, None)
    return sorted(by_id.values(), key=lambda b: (b["start"][:19], b["gacha_type"]))


# Snap's element enum (the game's ElementType).
ELEMENTS = {1: "Pyro", 2: "Hydro", 3: "Dendro", 4: "Electro", 5: "Cryo", 7: "Anemo", 8: "Geo"}
ENDGAME_HISTORY_DAYS = 40  # keep the previous period too, for players finishing it late


def _clean(text: str) -> str:
    return _TAGS.sub("", text).strip()


def _names(ids, name_by_id: dict[int, str], where: str) -> list[str]:
    out = []
    for i in ids or []:
        if i in name_by_id:
            out.append(name_by_id[i])
        elif i not in TRAVELERS:
            log.info("  %s: unknown character id %s", where, i)
    return out


def _monsters(waves: list[dict], monsters: dict[int, dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for wave in waves or []:
        for m in wave.get("Monsters") or []:
            info = monsters.get(m["Id"]) or {}
            name = info.get("Name") or info.get("Title")
            if name:
                counts[name] = counts.get(name, 0) + int(m.get("Count", 1))
    return [{"name": n, "count": c} for n, c in counts.items()]


def fetch_endgame(client: httpx.Client, name_by_id: dict[int, str]) -> dict:
    """Current, previous and announced periods of the three endgame modes.

    Times are server-local (the modes reset at 04:00 on each server), except Stygian
    Onslaught, which follows the version schedule and keeps its offset.
    """
    cutoff = datetime.now(UTC) - timedelta(days=ENDGAME_HISTORY_DAYS)

    def recent(rows: list[dict], end_key: str) -> list[dict]:
        return [r for r in rows if datetime.fromisoformat(r[end_key]) > cutoff]

    theater = [
        {
            "id": r["Id"],
            "start": _time(r["Begin"], keep_offset=False),
            "end": _time(r["End"], keep_offset=False),
            "elements": [ELEMENTS[e] for e in r["Elements"] if e in ELEMENTS],
            "special_guests": _names(r.get("SpecialAvatars"), name_by_id, "theater guests"),
            "opening": _names(r.get("InitialAvatars"), name_by_id, "theater opening"),
        }
        for r in recent(get_json(client, f"{SNAP}/RoleCombatSchedule.json"), "End")
    ]

    floors = {f["Id"]: f for f in get_json(client, f"{SNAP}/TowerFloor.json")}
    levels: dict[int, list[dict]] = {}
    for lv in get_json(client, f"{SNAP}/TowerLevel.json"):
        levels.setdefault(lv["GroupId"], []).append(lv)
    monsters = {m["DescribeId"]: m for m in get_json(client, f"{SNAP}/Monster.json")}
    abyss = []
    for r in recent(get_json(client, f"{SNAP}/TowerSchedule.json"), "Close"):
        out_floors = []
        for fid in r["FloorIds"]:
            f = floors.get(fid)
            if f is None:
                continue
            chambers = [
                {
                    "chamber": lv["Index"],
                    "enemy_level": lv["MonsterLevel"],
                    "first_half": _monsters(lv.get("FirstWaves"), monsters),
                    "second_half": _monsters(lv.get("SecondWaves"), monsters),
                }
                for lv in sorted(levels.get(f["LevelGroupId"], []), key=lambda x: x["Index"])
            ]
            out_floors.append(
                {
                    "floor": f["Index"],
                    "disorders": [_clean(d) for d in f.get("Descriptions") or []],
                    "first_half": [_clean(d) for d in f.get("FirstDescriptions") or []],
                    "second_half": [_clean(d) for d in f.get("SecondDescriptions") or []],
                    "chambers": chambers,
                }
            )
        abyss.append(
            {
                "id": r["Id"],
                "start": _time(r["Open"], keep_offset=False),
                "end": _time(r["Close"], keep_offset=False),
                "blessing": r.get("BuffName"),
                "blessing_text": [_clean(d) for d in r.get("Descriptions") or []],
                "floors": sorted(out_floors, key=lambda x: x["floor"]),
            }
        )

    _close_abyss_gaps(abyss)
    onslaught = [
        {
            "id": r["Id"],
            "name": r["Name"],
            "start": _time(r["Begin"], keep_offset=True),
            "end": _time(r["End"], keep_offset=True),
        }
        for r in recent(get_json(client, f"{SNAP}/HardChallengeSchedule.json"), "End")
    ]
    return {"theater": theater, "abyss": abyss, "onslaught": onslaught}


def check(items: list[dict], banners: list[dict], source_dir: Path) -> list[str]:
    names = {i["name"] for i in items}
    problems = []
    std = yaml.safe_load((source_dir / "standard_pool.yaml").read_text(encoding="utf-8"))
    for kind in ("characters", "weapons"):
        for e in std.get(kind, []):
            if e["name"] not in names:
                problems.append(f"standard_pool: unknown item {e['name']!r}")
    for b in banners:
        for n in b["featured5"] + b["featured4"]:
            if n not in names:
                problems.append(f"{b['id']}: unknown featured item {n!r}")
    return problems


def dump(path: Path, header: str, payload) -> None:
    text = yaml.safe_dump(payload, allow_unicode=True, sort_keys=False, width=100)
    path.write_text(header + text, encoding="utf-8")


def _header(stamp: str, *lines: str) -> str:
    return (
        f"# GENERATED by backend/app/gamedata/generate.py on {stamp}. Don't edit by hand.\n"
        + "".join(f"# {line}\n" for line in lines)
    )


SOURCE_NOTE = "Source: Snap.Metadata community fork (MIT). Game data © HoYoverse."


def _close_abyss_gaps(periods: list[dict]) -> None:
    """Spiral Abyss periods follow each other without a break, and Snap numbers them in order,
    but its dates are sometimes a month out (December 2026's said January): a period numbered
    straight after another starts when that one ends."""
    stamp = "%Y-%m-%d %H:%M:%S"
    periods.sort(key=lambda p: p["id"])
    for before, after in itertools.pairwise(periods):
        start = datetime.strptime(before["end"], stamp) + timedelta(seconds=1)
        late = datetime.strptime(after["start"], stamp) - start
        if after["id"] == before["id"] + 1 and late > timedelta(days=1):
            log.info("  fixed Abyss %s: %s -> %s", after["id"], after["start"], start)
            end = (start.replace(day=1) + timedelta(days=32)).replace(day=start.day)
            after["start"] = start.strftime(stamp)
            after["end"] = (end - timedelta(seconds=1)).strftime(stamp)


def update_endgame(
    client: httpx.Client, name_by_id: dict[int, str], stamp: str, out_dir: Path
) -> dict:
    endgame = fetch_endgame(client, name_by_id)
    note = _header(
        stamp,
        SOURCE_NOTE,
        "Times are server-local, except Stygian Onslaught (worldwide, with offset).",
        "Rules that aren't in the data (character counts per Theater difficulty) live in",
        "data/endgame_rules.yaml.",
    )
    dump(out_dir / "endgame.yaml", note, endgame)
    return endgame


def update_artifact_sets(client: httpx.Client, stamp: str, out_dir: Path) -> list[dict]:
    """Artifact set names and bonuses (used to read GOOD files and to show set bonuses)."""
    sets = [
        {
            "name": s["Name"],
            "pieces": list(s.get("NeedNumber") or []),
            "bonuses": [_clean(d) for d in s.get("Descriptions") or []],
            "icon": s.get("Icon") or None,
        }
        for s in get_json(client, f"{SNAP}/ReliquarySet.json")
        if s.get("Name")
    ]
    dump(out_dir / "artifact_sets.yaml", _header(stamp, SOURCE_NOTE), sets)
    return sets


# Upstream files our data is built from (keys of Snap's Meta.json, plus every Avatar/*).
# If none of them changed, there's nothing to regenerate.
UPSTREAM = (
    "GachaEvent",
    "Weapon",
    "Material",
    "AvatarPromote",
    "ReliquarySet",
    "RoleCombatSchedule",
    "TowerSchedule",
    "TowerFloor",
    "TowerLevel",
    "HardChallengeSchedule",
    "Monster",
)
META_FILE = "snap_meta.json"
# Bump when the generated files change shape (new fields), so the app regenerates its own
# copy and prefers a repo copy made by a newer generator.
GENERATOR_VERSION = 6  # 3: kit.roles; 4: on_field, keeps_working; 5: em_buffer; 6: abyss dates
GENERATED = (
    "items.yaml",
    "banners.yaml",
    "farming.yaml",
    "endgame.yaml",
    "artifact_sets.yaml",
    META_FILE,
)


def upstream_meta(client: httpx.Client) -> dict[str, str]:
    """Snap's file → content-hash map, reduced to the files we use."""
    meta = get_json(client, f"{SNAP}/Meta.json")
    return {k: v for k, v in meta.items() if k in UPSTREAM or k.startswith("Avatar")}


def generate(
    client: httpx.Client, out_dir: Path, source_dir: Path, only: str | None = None
) -> dict:
    """Write the generated data files to `out_dir`. Hand-maintained files (banner patches,
    standard pool) are read from `source_dir`. Returns a short summary."""
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    if only == "sets":
        return {"sets": len(update_artifact_sets(client, stamp, out_dir))}
    if only == "endgame":
        items = yaml.safe_load((source_dir / "items.yaml").read_text(encoding="utf-8"))
        name_by_id = {int(i["id"]): i["name"] for i in items if i["kind"] == "character"}
        e = update_endgame(client, name_by_id, stamp, out_dir)
        return {k: len(v) for k, v in e.items()}

    meta = upstream_meta(client)
    log.info("Fetching UIGF dictionary…")
    try:
        uigf = get_json(client, UIGF_DICT)
    except Exception as exc:  # noqa: BLE001  (only a cross-check: never worth failing for)
        log.info("  skipped: %s", type(exc).__name__)
        uigf = {}
    log.info("Fetching characters and weapons…")
    items, materials = fetch_items(client)
    name_by_id = {int(i["id"]): i["name"] for i in items}
    missing = [n for n in uigf if n not in {i["name"] for i in items}]
    if missing:
        log.info("  UIGF names not in Snap items: %s", missing[:10])
    log.info("Fetching banners…")
    banners = apply_patches(fetch_banners(client, name_by_id), source_dir)
    log.info("Fetching endgame schedules…")
    update_endgame(client, name_by_id, stamp, out_dir)
    log.info("Fetching artifact sets…")
    update_artifact_sets(client, stamp, out_dir)

    items.sort(key=lambda i: (i["kind"], -i["rarity"], i["name"]))
    note = _header(
        stamp,
        "Corrections go in data/banner_patches.yaml.",
        "Source: Snap.Metadata community fork (MIT) + UIGF item dictionary. Game data © HoYoverse.",
    )
    dump(out_dir / "items.yaml", note, items)
    dump(
        out_dir / "farming.yaml",
        _header(
            stamp,
            SOURCE_NOTE,
            "Derived from material ranks. Domains reset at 04:00 server time; series i is",
            "open on the listed days.",
        ),
        farming_schedule(items, materials),
    )
    dump(
        out_dir / "banners.yaml",
        note + "# Times with +08:00 are worldwide instants (version updates); times without an\n"
        "# offset are server-local.\n",
        banners,
    )
    stamped = {"_generator": GENERATOR_VERSION, **meta}
    (out_dir / META_FILE).write_text(
        json.dumps(stamped, indent=1, sort_keys=True), encoding="utf-8"
    )
    problems = check(items, banners, source_dir)
    for problem in problems:
        log.warning("%s", problem)
    return {"items": len(items), "banners": len(banners), "problems": problems}


def main() -> int:
    """Command line: regenerate the repo's data/ files."""
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    args = sys.argv[1:]
    only = args[1] if len(args) == 2 and args[0] == "--only" else None
    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        summary = generate(client, DATA, DATA, only)
    log.info("Done: %s", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
