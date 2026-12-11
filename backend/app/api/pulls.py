"""Route: what to pull. The banners open now against what's coming, for your teams and pulls.

"Coming" is only ever official: announced banners, characters HoYoverse has revealed on
HoYoLAB (services/news.py), and names the player typed into their wishlist. A revealed
character's kit isn't out yet, so they get odds but no team rating.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.banners import schedule
from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.routes import BudgetIn, CharacterStartIn
from app.api.teams import teams_response
from app.api.views import server_now
from app.gamedata.regions import utc_offset
from app.pity.config import Track
from app.pity.planner import (
    Budget,
    CharacterStart,
    Goal,
    TargetedStart,
    character_curve,
    plan_goals,
    pull_then_save,
    targeted_curve,
)
from app.storage import repository as repo

router = APIRouter(prefix="/api")

STRONG = 6  # team points that make a character worth pulling for
SOME = 3  # a nice extra; below this, saving usually wins
COSTLY = 0.3  # pulling now costs a coming character this much chance: the player decides


class PullPlanIn(BaseModel):
    character_start: CharacterStartIn = CharacterStartIn()
    budget: BudgetIn = BudgetIn()


def _when(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("T", " ")).replace(tzinfo=None)


def _pct(p: float) -> str:
    return f"{round(p * 100)}%"


def _slot(reveal: dict[str, Any], projected: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The version phase a revealed character's banner is in: {version, phase, start, end},
    phase None while HoYoverse hasn't said (then it's the version's first)."""
    phases = [
        {"version": v["version"], "phase": n, "start": _when(v[a]), "end": _when(v[b])}
        for v in projected
        for n, a, b in ((1, "phase1_start", "phase2_start"), (2, "phase2_start", "end"))
    ]
    if reveal["opens"]:
        opens = date.fromisoformat(reveal["opens"])
        near = [p for p in phases if abs(p["start"].date() - opens) <= timedelta(days=2)]
        return near[0] if near else None
    # Characters are usually revealed the version before theirs.
    told = datetime.fromisoformat(reveal["revealed_at"]).replace(tzinfo=None)
    later = next((p for p in phases if p["phase"] == 1 and p["start"] > told), None)
    return {**later, "phase": None} if later else None


# Not async: the team maths takes seconds the first time, and would hold up everyone else.
@router.post("/accounts/{uid}/pull-plan")
def pull_plan(
    body: PullPlanIn,
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    request: Request,
) -> dict[str, Any]:
    now = server_now(account.region)
    game = catalog.for_region(utc_offset(account.region))
    cs = body.character_start
    start = CharacterStart(cs.pity, cs.guaranteed, cs.radiance)
    b = body.budget

    def pulls_by(when: datetime) -> int:
        days = max(0, math.floor((when - now).total_seconds() / 86400))
        return Budget(b.primogems, b.fates, b.starglitter, b.daily_primogems, days).pulls()

    try:
        teams = json.loads(teams_response(account, session, catalog, request).body)
    except HTTPException:
        teams = None  # no characters synced: odds only
    value = {a["name"]: a for a in (teams or {}).get("current_banner", [])}
    owned = {r["name"] for r in (teams or {}).get("roster", [])}
    best_score = teams["teams"][0]["score"] if teams and teams["teams"] else None
    banner_names = {s.id: s.name for s in catalog.banners}

    # --- On the character banners now --------------------------------------------------
    now_rows: list[dict[str, Any]] = []
    fives: list[dict[str, Any]] = []
    for banner in game.active(Track.CHARACTER, now):
        for rarity, names in ((5, banner.featured5), (4, banner.featured4)):
            for name in names:
                if any(r["name"] == name for r in now_rows):
                    continue
                item = catalog.items.get(name)
                v = value.get(name)
                row = {
                    "name": name,
                    "icon": item.icon if item else None,
                    "element": item.element if item else None,
                    "rarity": rarity,
                    "banner": banner_names.get(banner.id),
                    "ends": banner.end.isoformat(sep=" "),
                    "days_left": round((banner.end - now).total_seconds() / 86400, 1),
                    "owned": name in owned,
                    "delta": v["delta"] if v else None,
                    "replaces": v["replaces"] if v else [],
                    "after": {"label": v["after"]["label"], "score": v["after"]["score"]}
                    if v
                    else None,
                }
                if rarity == 5:
                    row["pulls_by_end"] = pulls_by(banner.end)
                    row["chance"] = character_curve(1, start).within(row["pulls_by_end"])
                    fives.append(row)
                now_rows.append(row)

    # --- Coming: announced banners, official reveals, the player's own wishlist ----------
    sched = schedule(account, catalog)
    coming: list[dict[str, Any]] = []
    seen: set[str] = {r["name"].casefold() for r in now_rows}

    def add_coming(row: dict[str, Any]) -> None:
        if row["name"].casefold() in seen or row["name"] in owned:
            return
        seen.add(row["name"].casefold())
        coming.append(row)

    for banner in sched["upcoming"]:
        if banner["gacha_type"] not in ("301", "400"):
            continue
        for f in banner["featured5"]:
            add_coming(
                {
                    "name": f["name"],
                    "title": "",
                    "element": f.get("element"),
                    "icon": f.get("icon"),
                    "source": "banner",
                    "url": None,
                    "deadline": banner["end"],
                    "when": f"{banner['name']} · {banner['start'][:10]} to {banner['end'][:10]}",
                    "expected": False,
                    "phases": [],
                }
            )
    released = {i.name.casefold() for i in catalog.items.values()}
    for r in request.app.state.news_store.reveals():
        # Released already, or a 4★ (nobody saves for one of a banner's three 4★s).
        if r["name"].casefold() in released or r["rarity"] == 4:
            continue
        slot = _slot(r, sched["projected"])
        if slot is None or slot["end"] <= now:
            continue
        label = f"{slot['version']} phase {slot['phase']}"
        # Until HoYoverse says which phase, it's phase 1 (the earlier deadline) unless the
        # player picks phase 2.
        version = next(v for v in sched["projected"] if v["version"] == slot["version"])
        choices = [
            {
                "label": f"{slot['version']} phase {n}",
                "start": version[f"phase{n}_start"],
                "end": version["phase2_start" if n == 1 else "end"],
            }
            for n in (1, 2)
        ]
        add_coming(
            {
                "name": r["name"],
                "title": r["title"] or "",
                "element": r["element"],
                "icon": None,
                "source": "revealed",
                "url": r["url"],
                "revealed_at": r["revealed_at"],
                "banner": r["banner"],
                "rarity": r["rarity"],
                "deadline": slot["end"].isoformat(sep=" "),
                "when": label if slot["phase"] else f"Expected in {slot['version']}",
                "opens": slot["start"].isoformat(sep=" ") if slot["phase"] else None,
                "expected": slot["phase"] is None,
                "phases": [] if slot["phase"] else choices,
            }
        )
    for w in repo.wishlist(session, account.id):
        if w.kind != "character" or w.name.casefold() in released or w.target_date is None:
            continue
        add_coming(
            {
                "name": w.name,
                "title": "",
                "element": None,
                "icon": None,
                "source": "wishlist",
                "url": None,
                "deadline": w.target_date.isoformat(sep=" "),
                "when": f"{w.target_label or 'Your date'} · {w.target_date:%Y-%m-%d}",
                "expected": False,
                "phases": [],
            }
        )

    for row in coming:
        later = pulls_by(_when(row["deadline"]))
        row["pulls_by_then"] = later
        row["if_you_save"] = character_curve(1, start).within(later)
        row["if_you_pull"] = []
        for x in fives:
            plan = pull_then_save(x["pulls_by_end"], later, start)
            row["if_you_pull"].append({"name": x["name"], "later": plan.later, "both": plan.both})
        item = catalog.items.get(row["name"])
        row["rarity"] = item.rarity if item else row.get("rarity")

    # --- Who would lift your teams most, and when you can get them ----------------------
    on_banner_from = {
        f["name"]: banner
        for banner in sched["upcoming"]
        if banner["gacha_type"] in ("301", "400", "500")
        for f in banner["featured5"]
    }
    current_names = {r["name"] for r in now_rows}
    best_for_teams = []
    for a in (teams or {}).get("best_additions", [])[:6]:
        if a["name"] in current_names:
            when = "On a banner now"
        elif a["name"] in on_banner_from:
            ub = on_banner_from[a["name"]]
            when = f"On {ub['name']} from {ub['start'][:10]}"
        else:
            when = "Not on a banner yet"
        best_for_teams.append(
            {
                "name": a["name"],
                "icon": a["icon"],
                "element": a["element"],
                "rarity": a["rarity"],
                "delta": a["delta"],
                "replaces": a["replaces"],
                "when": when,
            }
        )

    return {
        "server_time": now.isoformat(sep=" "),
        "verdict": _verdict(fives, coming, teams, best_score),
        "now": now_rows,
        "everyone": (teams or {}).get("banner_all"),
        "coming": coming,
        "best_for_teams": best_for_teams,
        "rated": teams is not None,
        "notes": [
            "Odds use your pity, guarantee and Capturing Radiance, and the pulls you'll have by "
            "each date. Each coming character's odds assume you save for them alone.",
            *(
                [
                    "“Expected” characters' banners aren't announced yet: they're counted in "
                    "the next version (HoYoverse usually reveals characters the version "
                    "before), with pulls until its phase 1 ends, as a featured 5★."
                ]
                if any(row["expected"] for row in coming)
                else []
            ),
        ],
    }


class WeaponStartIn(BaseModel):
    pity: int = Field(default=0, ge=0, le=79)
    guaranteed: bool = False


class GoalIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["character", "weapon"]
    deadline: datetime  # server-local: the end of the banner it's on


class GoalsIn(BaseModel):
    character_start: CharacterStartIn = CharacterStartIn()
    weapon_start: WeaponStartIn = WeaponStartIn()
    budget: BudgetIn = BudgetIn()
    goals: list[GoalIn] = Field(min_length=1, max_length=10)


@router.post("/accounts/{uid}/pull-plan/goals")
def plan_for_goals(body: GoalsIn, account: AccountDep) -> dict[str, Any]:
    """Can I get all of these? The goals in deadline order from one budget: the chance of
    having everything so far after each one, and what skipping any one does for the rest."""
    now = server_now(account.region)
    b = body.budget

    def pulls_by(when: datetime) -> int:
        days = max(0, math.floor((when - now).total_seconds() / 86400))
        return Budget(b.primogems, b.fates, b.starglitter, b.daily_primogems, days).pulls()

    # By deadline; on the same date a character before their weapon, otherwise as given.
    goals = sorted(
        body.goals,
        key=lambda g: (g.deadline.replace(tzinfo=None), g.kind != "character"),
    )
    plan = [
        # One weapon banner is open at a time: weapons with the same deadline are on it.
        Goal(g.kind, pulls_by(g.deadline.replace(tzinfo=None)), str(g.deadline.date()))
        for g in goals
    ]
    cs, ws = body.character_start, body.weapon_start
    char_start = CharacterStart(cs.pity, cs.guaranteed, cs.radiance)
    weapon_start = TargetedStart(ws.pity, ws.guaranteed, 0)
    ladder = plan_goals(plan, char_start, weapon_start)

    # Average pulls: the first goal of each kind from your state, later ones from scratch.
    expected, seen = 0.0, set()
    for g in plan:
        if g.kind == "character":
            curve = character_curve(1, None if "character" in seen else char_start)
        else:
            start = TargetedStart() if "weapon" in seen else weapon_start
            curve = targeted_curve(Track.WEAPON, 1, start)
        expected += curve.expected
        seen.add(g.kind)

    return {
        "goals": [
            {
                "name": g.name,
                "kind": g.kind,
                "deadline": g.deadline.replace(tzinfo=None).isoformat(sep=" "),
                "pulls_by_then": p.pulls,
                "all_so_far": chance,
            }
            for g, p, chance in zip(goals, plan, ladder, strict=True)
        ],
        "all": ladder[-1],
        "skip": [
            {
                "name": g.name,
                "kind": g.kind,
                "rest": plan_goals(plan[:i] + plan[i + 1 :], char_start, weapon_start)[-1],
            }
            for i, g in enumerate(goals)
        ]
        if len(goals) > 1
        else [],
        "expected_pulls": round(expected),
        "pulls_available": max(p.pulls for p in plan),
    }


def _verdict(
    fives: list[dict[str, Any]],
    coming: list[dict[str, Any]],
    teams: dict[str, Any] | None,
    best_score: int | None,
) -> dict[str, Any]:
    if not fives:
        return {
            "kind": "save",
            "title": "No character banner is open",
            "lines": ["Save your pulls for the next one."]
            + [
                f"{y['name']} ({y['when'].split(' · ')[0]}): {_pct(y['if_you_save'])} if you save."
                for y in coming[:3]
            ],
        }
    rated = [x for x in fives if x["delta"] is not None and not x["owned"]]
    new = [x for x in fives if not x["owned"]]
    x = max(rated, key=lambda r: r["delta"]) if rated else (new or fives)[0]
    lines: list[str] = []
    if teams is None:
        kind, title = "unknown", f"{x['name']}: link your account to rate them"
        lines.append(f"With every pull you have by then: {_pct(x['chance'])} to get them.")
    elif x["owned"]:
        kind, title = "save", f"You have {x['name']} already"
        lines.append("Another copy is a constellation. Pull only if you want one.")
    elif x["delta"] is None:  # no kit in our data yet, or too few characters for a team
        kind, title = "unknown", f"{x['name']} can't be rated for your teams yet"
        lines.append(f"With every pull you have by then: {_pct(x['chance'])} to get them.")
    else:
        d = x["delta"]
        after = x["after"]
        gain = (
            f"{x['name']} takes your best team from {best_score} to {after['score']} "
            f"({after['label']})."
            if after and best_score is not None and d > 0
            else f"{x['name']} doesn't improve your best team."
        )
        if d >= STRONG:
            kind, title = "pull", f"Pull for {x['name']}"
        elif d >= SOME:
            kind, title = "maybe", f"{x['name']} is a nice extra"
        else:
            kind, title = "save", f"Skip {x['name']}, save instead"
        lines.append(gain)
        if x["chance"] < 0.25 and kind != "save":
            kind, title = "save", f"{x['name']} is out of reach this time"
        lines.append(
            f"With every pull you'll have by the banner's end: {_pct(x['chance'])} to get them."
        )
    costly = []  # coming characters that pulling now would put out of reach
    for y in coming[:3]:
        after_pull = next((p for p in y["if_you_pull"] if p["name"] == x["name"]), None)
        if after_pull is None:
            continue
        lines.append(
            f"{y['name']} ({y['when'].split(' · ')[0]}): {_pct(y['if_you_save'])} if you save, "
            f"{_pct(after_pull['later'])} if you pull for {x['name']} first."
        )
        if y["if_you_save"] - after_pull["later"] >= COSTLY:
            costly.append(y["name"])
    # Whether a coming character is worth it is the player's call (their kit isn't out yet).
    if kind in ("pull", "maybe") and costly:
        kind = "choose"
        title = f"{x['name']} now, or save for {' or '.join(costly[:2])}"
    return {"kind": kind, "title": title, "lines": lines, "about": x["name"]}
