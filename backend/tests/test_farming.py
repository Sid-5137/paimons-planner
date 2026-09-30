from datetime import UTC, datetime

from app.api.farming import resin_now
from app.recommend.farming import Need, build_tasks, plan_today

TALENTS = {
    0: {
        "index": 0,
        "name": "Freedom",
        "region": "Mondstadt",
        "days": ["Monday", "Thursday", "Sunday"],
    },
    1: {
        "index": 1,
        "name": "Resistance",
        "region": "Mondstadt",
        "days": ["Tuesday", "Friday", "Sunday"],
    },
}
WEAPONS = {
    0: {
        "index": 0,
        "name": "Tile of Decarabian's Tower",
        "region": "Mondstadt",
        "days": ["Monday", "Thursday", "Sunday"],
    },
}


def need(name="Diluc", level=70, cap=80, talents=(4, 4), weight=1.0, **extra):
    return Need(
        name=name,
        level=level,
        level_cap=cap,
        weight=weight,
        talents={"skill": talents[0], "burst": talents[1]},
        key_talents=("skill", "burst"),
        materials={"talent_series": 1, "boss": "Everflame Seed", "weekly_boss": "Dvalin's Plume"},
        **extra,
    )


def test_diluc_at_70_needs_a_boss_books_weapon_and_exp():
    tasks = build_tasks(
        [need(weapon="Rainslasher", weapon_level=50, weapon_series=0)], TALENTS, WEAPONS
    )
    by_kind = {t.kind: t for t in tasks}
    assert set(by_kind) == {"boss", "talent", "weapon", "exp"}
    assert by_kind["boss"].title == "Everflame Seed"
    assert by_kind["talent"].characters[0]["why"] == "Skill 4→6, Burst 4→6"
    assert by_kind["talent"].days == ("Tuesday", "Friday", "Sunday")
    assert tasks[0].kind == "boss"  # ascending comes first


def test_todays_runs_fit_the_resin_and_closed_domains_wait():
    tasks = build_tasks(
        [need(weapon="Rainslasher", weapon_level=50, weapon_series=0)], TALENTS, WEAPONS
    )
    plan = plan_today(tasks, "Tuesday", resin=100, weekly_left=3)
    runs = {t.kind: t.runs for t in plan["tasks"]}
    assert runs["boss"] == 2 and runs["talent"] == 1 and plan["left_over"] == 0
    later = {t.kind: t for t in plan["later"]}
    assert later["weapon"].next_day("Tuesday") == "Thursday"


def test_weekly_boss_only_for_talents_seven_and_up_and_only_with_discounts_left():
    high = need(level=80, cap=90, talents=(6, 6))
    tasks = build_tasks([high], TALENTS, WEAPONS)
    assert any(t.kind == "weekly" for t in tasks)
    assert not any(t.kind == "weekly" for t in build_tasks([need()], TALENTS, WEAPONS))
    plan = plan_today(tasks, "Tuesday", resin=200, weekly_left=0)
    assert all(t.kind != "weekly" for t in plan["tasks"])


def test_a_task_is_valued_by_its_top_three_characters():
    many = [need(name=f"C{i}", level=40, cap=80, weight=1.0) for i in range(10)]
    exp = next(t for t in build_tasks(many, TALENTS, WEAPONS) if t.kind == "exp")
    assert len(exp.characters) == 10
    assert round(exp.value, 6) == round(sum(exp.gains[:3]), 6)


def test_resin_refills_since_the_last_sync():
    status = {
        "fetched_at": "2026-09-30T10:00:00Z",
        "notes": {"resin": 50, "max_resin": 200, "weekly_boss_discounts_left": 2},
    }
    later = datetime(2026, 9, 30, 11, 20, tzinfo=UTC)  # 80 minutes → 10 resin
    assert resin_now(status, later) == (60, 200, 2)
    assert resin_now({"notes_error": "hidden"}) == (None, None, None)
