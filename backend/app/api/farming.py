"""Route: what to farm today (resin plan) for a linked account."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.teams import _load
from app.api.views import server_now
from app.recommend.build import level_cap, map_talents
from app.recommend.farming import WEEKDAYS, Need, Task, build_tasks, plan_today
from app.recommend.teams import best_teams
from app.services.teams import enablers_map, potential_members
from app.storage import repository as repo

router = APIRouter(prefix="/api")

RESIN_MINUTES = 8  # one Original Resin every 8 minutes
# How much a character matters for farming, before their current strength is added in.
IN_BEST_TEAMS, IN_FUTURE_TEAMS, OTHER_BUILT = 1.6, 1.3, 1.0
SHOWN = 8


def resin_now(status: dict[str, Any] | None, now: datetime | None = None):
    """(resin now, max resin, weekly boss discounts left) from the last synced notes.

    Resin refills while the app isn't looking, so time since the sync is added back.
    """
    notes = (status or {}).get("notes") or {}
    if "resin" not in notes:
        return None, None, None
    resin, top = int(notes["resin"]), int(notes.get("max_resin") or 200)
    fetched = (status or {}).get("fetched_at")
    if fetched and resin < top:
        since = (now or datetime.now(UTC)) - datetime.fromisoformat(fetched.replace("Z", "+00:00"))
        resin = min(top, resin + max(0, int(since.total_seconds() // (RESIN_MINUTES * 60))))
    return resin, top, notes.get("weekly_boss_discounts_left")


def _task_view(t: Task, icons: dict[str, str | None], today: str) -> dict[str, Any]:
    return {
        "key": t.key,
        "kind": t.kind,
        "title": t.title,
        "where": t.where,
        "resin": t.resin,
        "runs": t.runs,
        "days": list(t.days) if t.days else None,
        "next_day": t.next_day(today),
        "characters": [{**c, "icon": icons.get(c["name"])} for c in t.characters],
    }


@router.get("/accounts/{uid}/farming")
def farming(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    _, members, roster, checks = _load(session, account, catalog)
    enablers = enablers_map(catalog)
    in_use = {n for t in best_teams(members, enablers, k=3) for n in t.members}
    imagined = potential_members(members, account.adventure_rank)
    future = {
        n for t in best_teams(imagined, enablers, k=3, pool_limit=len(imagined)) for n in t.members
    }
    power = {m.name: m.power for m in members}
    icons = {m.name: m.icon for m in members}
    cap = level_cap(account.adventure_rank)

    needs = []
    for c in roster:
        name, check = c["name"], checks[c["name"]]
        if name in in_use:
            base = IN_BEST_TEAMS
        elif name in future:
            base = IN_FUTURE_TEAMS
        elif check.status in ("building", "built"):
            base = OTHER_BUILT
        else:
            continue  # not built and in no team we'd suggest: nothing to farm for them yet
        item = catalog.items.get(name)
        kit = (item.kit if item else None) or {}
        profile = catalog.profile_for(name, c["element"])
        weapon = c.get("weapon") or {}
        weapon_item = catalog.items.get(weapon.get("name", ""))
        needs.append(
            Need(
                name=name,
                level=int(c["level"]),
                level_cap=cap,
                weight=base * (0.6 + power.get(name, 0)),
                talents=map_talents(c, kit.get("talent_names")),
                key_talents=profile.key_talents,
                materials=kit.get("materials") or {},
                weapon=weapon.get("name"),
                weapon_level=int(weapon.get("level", 1)),
                weapon_rarity=int(weapon.get("rarity", 3)),
                weapon_series=weapon_item.material_series if weapon_item else None,
                artifact_issues=[f.message for f in check.findings if f.area == "artifacts"],
                artifact_set=profile.sets[0] if profile.sets else None,
            )
        )

    schedule = catalog.farming or {}
    talent_series = {s["index"]: s for s in schedule.get("talent_books") or []}
    weapon_series = {s["index"]: s for s in schedule.get("weapon_materials") or []}
    tasks = build_tasks(needs, talent_series, weapon_series)

    status_row = repo.get_status(session, account.id)
    status = json.loads(status_row.data) if status_row else None
    resin, max_resin, weekly_left = resin_now(status)
    now = server_now(account.region)
    reset = int(schedule.get("reset_hour", 4))
    today = WEEKDAYS[(now - timedelta(hours=reset)).weekday()]
    plan = plan_today(tasks, today, resin, weekly_left)
    # "Coming up": soonest day first, most useful first within a day.
    start = WEEKDAYS.index(today)
    plan["later"].sort(
        key=lambda t: ((WEEKDAYS.index(t.next_day(today) or today) - start) % 7 or 7, -t.value)
    )

    week = [
        {"day": day, "domains": [t.title for t in tasks if t.days and day in t.days]}
        for day in WEEKDAYS
    ]
    return {
        "today": today,
        "resin": resin,
        "max_resin": max_resin,
        "weekly_boss_discounts_left": weekly_left,
        "budget": plan["budget"],
        "left_over": plan["left_over"],
        "tasks": [_task_view(t, icons, today) for t in plan["tasks"][:SHOWN]],
        "later": [_task_view(t, icons, today) for t in plan["later"][:SHOWN]],
        "week": week,
    }
