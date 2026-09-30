"""Regenerate data/items.yaml, data/banners.yaml and data/endgame.yaml from upstream sources.

Run from backend/:  uv run python scripts/update_gamedata.py [--only endgame|sets]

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

import re
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import yaml

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data"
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
        "talent_names": {
            "normal": skills[0]["Name"] if skills else None,
            "skill": skills[1]["Name"] if len(skills) > 1 else None,
            "burst": burst.get("Name"),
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
            print(f"  characters: {i}/{len(avatar_paths)}", file=sys.stderr)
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
            print(f"  fixed phase-2 start {b['id']}: {b['start']} -> {expected}", file=sys.stderr)
            b["start"] = expected


def apply_patches(banners: list[dict]) -> list[dict]:
    path = DATA / "banner_patches.yaml"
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
            print(f"  {where}: unknown character id {i}", file=sys.stderr)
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


def check(items: list[dict], banners: list[dict]) -> list[str]:
    names = {i["name"] for i in items}
    problems = []
    std = yaml.safe_load((DATA / "standard_pool.yaml").read_text(encoding="utf-8"))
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


def update_endgame(client: httpx.Client, name_by_id: dict[int, str], stamp: str) -> dict:
    endgame = fetch_endgame(client, name_by_id)
    note = (
        f"# GENERATED by backend/scripts/update_gamedata.py on {stamp}. Don't edit by hand.\n"
        "# Source: Snap.Metadata community fork (MIT). Game data © HoYoverse.\n"
        "# Times are server-local, except Stygian Onslaught (worldwide, with offset).\n"
        "# Rules that aren't in the data (character counts per Theater difficulty) live in\n"
        "# data/endgame_rules.yaml.\n"
    )
    dump(DATA / "endgame.yaml", note, endgame)
    return endgame


def update_artifact_sets(client: httpx.Client, stamp: str) -> list[dict]:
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
    note = (
        f"# GENERATED by backend/scripts/update_gamedata.py on {stamp}. Don't edit by hand.\n"
        "# Source: Snap.Metadata community fork (MIT). Game data © HoYoverse.\n"
    )
    dump(DATA / "artifact_sets.yaml", note, sets)
    return sets


def main() -> int:
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    headers = {"User-Agent": "PaimonsPlanner-gamedata/0.1 (personal wish tracker)"}
    if sys.argv[1:] == ["--only", "sets"]:
        with httpx.Client(headers=headers, follow_redirects=True) as client:
            sets = update_artifact_sets(client, stamp)
        print(f"Wrote {len(sets)} artifact sets.", file=sys.stderr)
        return 0
    if sys.argv[1:] == ["--only", "endgame"]:
        items = yaml.safe_load((DATA / "items.yaml").read_text(encoding="utf-8"))
        name_by_id = {int(i["id"]): i["name"] for i in items if i["kind"] == "character"}
        with httpx.Client(headers=headers, follow_redirects=True) as client:
            e = update_endgame(client, name_by_id, stamp)
        print(
            f"Wrote {len(e['theater'])} Theater, {len(e['abyss'])} Abyss and "
            f"{len(e['onslaught'])} Onslaught periods.",
            file=sys.stderr,
        )
        return 0
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        print("Fetching UIGF dictionary…", file=sys.stderr)
        uigf = get_json(client, UIGF_DICT)
        print("Fetching characters and weapons…", file=sys.stderr)
        items, materials = fetch_items(client)
        name_by_id = {int(i["id"]): i["name"] for i in items}
        missing = [n for n in uigf if n not in {i["name"] for i in items}]
        if missing:
            print(f"  UIGF names not in Snap items: {missing[:10]}", file=sys.stderr)
        print("Fetching banners…", file=sys.stderr)
        banners = apply_patches(fetch_banners(client, name_by_id))
        print("Fetching endgame schedules…", file=sys.stderr)
        update_endgame(client, name_by_id, stamp)
        print("Fetching artifact sets…", file=sys.stderr)
        update_artifact_sets(client, stamp)

    items.sort(key=lambda i: (i["kind"], -i["rarity"], i["name"]))
    note = (
        f"# GENERATED by backend/scripts/update_gamedata.py on {stamp}. Don't edit by hand;\n"
        "# put corrections in data/banner_patches.yaml.\n"
        "# Source: Snap.Metadata community fork (MIT) + UIGF item dictionary.\n"
        "# Game data © HoYoverse.\n"
    )
    dump(DATA / "items.yaml", note, items)
    dump(
        DATA / "farming.yaml",
        note.replace("put corrections in data/banner_patches.yaml", "derived from material ranks")
        + "# Domains reset at 04:00 server time; series i is open on the listed days.\n",
        farming_schedule(items, materials),
    )
    dump(
        DATA / "banners.yaml",
        note + "# Times with +08:00 are worldwide instants (version updates); times without an\n"
        "# offset are server-local.\n",
        banners,
    )
    problems = check(items, banners)
    for p in problems:
        print(f"WARNING: {p}", file=sys.stderr)
    print(f"Wrote {len(items)} items and {len(banners)} banners.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
