"""Farming plan: what to spend resin on today, and what waits for another day.

Pure: takes each character's needs (from the roster, build check and game data) and the
domain schedule, and returns ranked tasks with a plain-language reason for each.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.recommend.build import talent_cap

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
RESIN = {"boss": 40, "weekly": 30, "talent": 20, "weapon": 20, "artifacts": 20, "exp": 20}
# Most runs worth suggesting in one day, so one task doesn't eat all the resin.
MAX_RUNS = {"boss": 2, "weekly": 1, "talent": 3, "weapon": 3, "artifacts": 4, "exp": 2}
# How much each kind of upgrade is worth per character weight. Ascending unlocks levels
# and talent caps, so it comes first; artifact runs are a long grind with random drops.
KIND_VALUE = {
    "boss": 1.5,
    "weapon": 1.2,
    "talent": 1.0,
    "weekly": 0.8,
    "artifacts": 0.7,
    "exp": 0.6,
}
ASCENSION_LEVELS = (20, 40, 50, 60, 70, 80)
WEEKLY_FROM_TALENT = 6  # talent levels 7 and up also need a weekly boss drop
DEFAULT_RESIN = 180  # one day's regeneration, when we can't see the real amount
TOP_HELPED = 3
TALENT_LABEL = {"normal": "Normal Attack", "skill": "Skill", "burst": "Burst"}


@dataclass
class Need:
    """What one character still needs, and how much they matter to you."""

    name: str
    level: int
    level_cap: int
    weight: float  # higher = in teams you use, and already strong
    talents: dict[str, int]
    key_talents: tuple[str, ...]
    materials: dict[str, Any]  # talent_book, talent_series, boss, weekly_boss
    weapon: str | None = None
    weapon_level: int = 1
    weapon_rarity: int = 3
    weapon_series: int | None = None
    artifact_issues: list[str] = field(default_factory=list)
    artifact_set: str | None = None


@dataclass
class Task:
    key: str
    kind: str  # boss | weekly | talent | weapon | artifacts | exp
    title: str
    where: str
    resin: int
    days: tuple[str, ...] | None  # None: any day
    characters: list[dict[str, str]] = field(default_factory=list)  # {"name", "why"}
    value: float = 0.0  # the most any TOP_HELPED characters gain from it
    runs: int = 0  # suggested runs today
    gains: list[float] = field(default_factory=list, repr=False)  # parallel to characters

    def open_on(self, day: str) -> bool:
        return self.days is None or day in self.days

    def next_day(self, today: str) -> str | None:
        if self.days is None:
            return today
        start = WEEKDAYS.index(today)
        for i in range(1, 8):
            day = WEEKDAYS[(start + i) % 7]
            if day in self.days:
                return day
        return None


def _add(tasks: dict[str, Task], template: Task, who: str, why: str, value: float) -> None:
    task = tasks.setdefault(template.key, template)
    task.characters.append({"name": who, "why": why})
    task.gains.append(value)


def _finish(task: Task) -> Task:
    """Order a task's characters by how much they gain, and value it by its top few: a
    domain that helps fifteen half-used characters isn't worth fifteen times more."""
    order = sorted(range(len(task.characters)), key=lambda i: -task.gains[i])
    task.characters = [task.characters[i] for i in order]
    task.gains = [task.gains[i] for i in order]
    task.value = sum(task.gains[:TOP_HELPED])
    return task


def _talent_label(talent: str, now: int, cap: int) -> str:
    return f"{TALENT_LABEL.get(talent, talent)} {now}→{cap}"


def build_tasks(
    needs: list[Need],
    talent_series: dict[int, dict[str, Any]],
    weapon_series: dict[int, dict[str, Any]],
) -> list[Task]:
    tasks: dict[str, Task] = {}
    for n in needs:
        mats = n.materials or {}

        # Ascension: at a level cap and allowed to go higher → boss drops (from Lv 40 on).
        if n.level in ASCENSION_LEVELS and n.level < n.level_cap and n.level >= 40:
            boss = mats.get("boss")
            if boss:
                _add(
                    tasks,
                    Task(f"boss:{boss}", "boss", f"{boss}", "Normal boss", RESIN["boss"], None),
                    n.name,
                    f"to ascend past Lv {n.level}",
                    n.weight * KIND_VALUE["boss"],
                )

        # Talents: key talents below what the current ascension allows.
        cap = talent_cap(n.level)
        behind = {t: n.talents.get(t, 1) for t in n.key_talents if n.talents.get(t, 1) < cap}
        series = talent_series.get(mats.get("talent_series", -1))
        if behind and series:
            gap = sum(cap - lvl for lvl in behind.values())
            labels = ", ".join(_talent_label(t, lvl, cap) for t, lvl in behind.items())
            _add(
                tasks,
                Task(
                    f"talent:{series['name']}",
                    "talent",
                    f"Teachings of {series['name']}",
                    f"{series.get('region') or ''} talent domain".strip(),
                    RESIN["talent"],
                    tuple(series["days"]),
                ),
                n.name,
                labels,
                n.weight * KIND_VALUE["talent"] * min(gap, 6) / 3,
            )
            weekly = mats.get("weekly_boss")
            if weekly and cap > WEEKLY_FROM_TALENT and max(behind.values()) >= WEEKLY_FROM_TALENT:
                _add(
                    tasks,
                    Task(
                        f"weekly:{weekly}", "weekly", weekly, "Weekly boss", RESIN["weekly"], None
                    ),
                    n.name,
                    "talents 7 and up",
                    n.weight * KIND_VALUE["weekly"],
                )

        # Weapon: well behind the character → it will need ascension materials.
        w_series = weapon_series.get(n.weapon_series) if n.weapon_series is not None else None
        if w_series and n.weapon_rarity >= 3 and n.weapon_level < n.level - 9:
            _add(
                tasks,
                Task(
                    f"weapon:{w_series['name']}",
                    "weapon",
                    w_series["name"],
                    f"{w_series.get('region') or ''} weapon domain".strip(),
                    RESIN["weapon"],
                    tuple(w_series["days"]),
                ),
                n.name,
                f"{n.weapon} Lv {n.weapon_level} → {n.level}",
                n.weight * KIND_VALUE["weapon"],
            )

        # Artifacts: the build check found gaps (empty or low slots, wrong main stats, set).
        if n.artifact_issues and n.artifact_set:
            _add(
                tasks,
                Task(
                    f"artifacts:{n.artifact_set}",
                    "artifacts",
                    n.artifact_set,
                    "Artifact domain",
                    RESIN["artifacts"],
                    None,
                ),
                n.name,
                n.artifact_issues[0],
                n.weight * KIND_VALUE["artifacts"] * min(len(n.artifact_issues), 3),
            )

        # Levels: well below the cap → character EXP from Ley Line Blossoms.
        if n.level_cap - n.level >= 10:
            _add(
                tasks,
                Task("exp", "exp", "Blossom of Revelation", "Ley Line (character EXP)", 20, None),
                n.name,
                f"Lv {n.level} → {n.level_cap}",
                n.weight * KIND_VALUE["exp"] * 0.5,
            )
    return sorted((_finish(t) for t in tasks.values()), key=lambda t: -t.value)


def plan_today(
    tasks: list[Task], today: str, resin: int | None, weekly_left: int | None
) -> dict[str, Any]:
    """Split tasks into today (with suggested runs for the resin you have) and later."""
    budget = DEFAULT_RESIN if resin is None else resin
    left = budget
    today_tasks, later = [], []
    for t in tasks:
        if not t.open_on(today):
            later.append(t)
            continue
        if t.kind == "weekly" and weekly_left is not None and weekly_left <= 0:
            later.append(t)  # no discounted runs left this week
            continue
        cap = MAX_RUNS[t.kind]
        if t.kind == "weekly" and weekly_left is not None:
            cap = min(cap, weekly_left)
        t.runs = min(cap, left // t.resin)
        left -= t.runs * t.resin
        today_tasks.append(t)
    return {
        "today": today,
        "resin": resin,
        "budget": budget,
        "left_over": left,
        "tasks": today_tasks,
        "later": later,
    }
