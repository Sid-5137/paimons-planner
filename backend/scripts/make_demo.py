"""Generate a demo UIGF file by simulating pulls on the real 2025–2026 banners.

Run from backend/:  uv run python scripts/make_demo.py
Then import var/demo_uigf.json on the Import page ("Export file" tab). Demo UID: 800000001.
"""

import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from app.gamedata.catalog import Catalog  # noqa: E402
from app.pity.config import DEFAULT_RULES, Track  # noqa: E402

cat = Catalog.load(BACKEND.parent / "data")
game = cat.for_region(8)
rng = random.Random(42)
UID = "800000001"
STD_CHARS = ["Diluc", "Jean", "Keqing", "Mona", "Qiqi", "Tighnari", "Dehya", "Yumemizuki Mizuki"]
STD_WEAPONS = [
    "Amos' Bow",
    "Skyward Harp",
    "Aquila Favonia",
    "Skyward Blade",
    "Wolf's Gravestone",
    "Skyward Pride",
    "Skyward Atlas",
    "Lost Prayer to the Sacred Winds",
    "Primordial Jade Winged-Spear",
    "Skyward Spine",
]
FOUR_POOL = [
    "Bennett",
    "Xingqiu",
    "Xiangling",
    "Fischl",
    "Sucrose",
    "Beidou",
    "Diona",
    "Sayu",
    "Rosaria",
    "Faruzan",
    "The Flute",
    "Sacrificial Sword",
    "Favonius Lance",
    "Rust",
    "The Widsith",
    "Favonius Codex",
    "Rainslasher",
    "Dragon's Bane",
]
THREE_POOL = [
    "Cool Steel",
    "Harbinger of Dawn",
    "Debate Club",
    "Slingshot",
    "Magic Guide",
    "Black Tassel",
    "Thrilling Tales of Dragon Slayers",
    "Sharpshooter's Oath",
]

next_id = 1_780_000_000_000_000_000
records = []


def add(gacha_type, t, name, kind, rank):
    global next_id
    next_id += rng.randint(1, 30)
    item = cat.items.get(name)
    records.append(
        {
            "uigf_gacha_type": "301" if gacha_type == "400" else gacha_type,
            "gacha_type": gacha_type,
            "item_id": item.id if item else "",
            "count": "1",
            "time": t.strftime("%Y-%m-%d %H:%M:%S"),
            "name": name,
            "item_type": kind,
            "rank_type": str(rank),
            "id": str(next_id),
        }
    )


def simulate(track, sessions):
    """sessions: list of (gacha_type, datetime, number_of_pulls)."""
    tr = DEFAULT_RULES.tracks[track]
    rad = DEFAULT_RULES.radiance
    n5 = n4 = 0
    guaranteed = False
    counter = 0
    for gacha_type, t, count in sessions:
        banner = game.banner_at(gacha_type, t)
        for i in range(count):
            stamp = t + timedelta(seconds=(i // 10) * 40)
            n5 += 1
            n4 += 1
            if rng.random() < tr.five.prob(n5):
                n5 = 0
                if track is Track.CHARACTER:
                    if guaranteed:
                        name, guaranteed = banner.featured5[0], False
                    else:
                        trig = rad.trigger_chance(counter)
                        if rng.random() < trig:
                            name, counter = banner.featured5[0], rad.reset_to
                        elif rng.random() < 0.5:
                            name, counter = banner.featured5[0], max(0, counter - 1)
                        else:
                            name, guaranteed = rng.choice(STD_CHARS[:5]), True
                            counter = min(3, counter + 1)
                    add(gacha_type, stamp, name, "Character", 5)
                elif track is Track.WEAPON:
                    if guaranteed or rng.random() < 0.75:
                        name, guaranteed = rng.choice(banner.featured5), False
                    else:
                        name, guaranteed = rng.choice(STD_WEAPONS), True
                    add(gacha_type, stamp, name, "Weapon", 5)
                elif track is Track.CHRONICLED:
                    add(gacha_type, stamp, rng.choice(banner.featured5), "Character", 5)
                else:
                    add(
                        gacha_type,
                        stamp,
                        rng.choice(STD_CHARS[:5] + STD_WEAPONS[:3]),
                        "Character",
                        5,
                    )
                continue
            if rng.random() < tr.four.prob(n4):
                n4 = 0
                pool = (
                    list(banner.featured4)
                    if banner and banner.featured4 and rng.random() < 0.5
                    else FOUR_POOL
                )
                name = rng.choice(pool)
                item = cat.items.get(name)
                add(
                    gacha_type,
                    stamp,
                    name,
                    "Weapon" if item and item.kind == "weapon" else "Character",
                    4,
                )
                continue
            add(gacha_type, stamp, rng.choice(THREE_POOL), "Weapon", 3)


def at(day, hour=20):
    return datetime.fromisoformat(day) + timedelta(hours=hour)


char_sessions = []
for day, n in [
    ("2025-10-02", 40),
    ("2025-10-20", 50),
    ("2025-12-01", 60),
    ("2026-01-15", 70),
    ("2026-02-28", 40),
    ("2026-04-05", 80),
    ("2026-05-02", 60),
    ("2026-06-12", 50),
    ("2026-07-05", 70),
    ("2026-08-15", 60),
    ("2026-09-05", 30),
    ("2026-09-25", 57),
]:
    t = at(day)
    char_sessions.append(("301" if rng.random() < 0.8 else "400", t, n))
simulate(Track.CHARACTER, char_sessions)
simulate(
    Track.WEAPON,
    [("302", at("2026-02-01"), 45), ("302", at("2026-07-06"), 60), ("302", at("2026-09-26"), 22)],
)
simulate(
    Track.STANDARD,
    [("200", at(d), n) for d, n in [("2025-11-10", 30), ("2026-03-10", 40), ("2026-08-01", 25)]],
)
simulate(Track.CHRONICLED, [("500", at("2026-07-10"), 35)])

doc = {
    "info": {
        "export_timestamp": 1790000000,
        "export_app": "demo",
        "export_app_version": "1",
        "version": "v4.2",
    },
    "hk4e": [{"uid": UID, "timezone": 8, "lang": "en-us", "list": records}],
}
out = BACKEND / "var" / "demo_uigf.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(doc), encoding="utf-8")
fives = [r for r in records if r["rank_type"] == "5"]
print(
    len(records), "records;", len(fives), "5-stars:", [(r["gacha_type"], r["name"]) for r in fives]
)
