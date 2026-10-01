"""Route: endgame plans for Spiral Abyss, Imaginarium Theater and Stygian Onslaught."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Request

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.teams import _member_view, _members, _snapshot, kept, team_view
from app.api.views import server_now
from app.gamedata.catalog import Catalog, _parse_time
from app.gamedata.regions import utc_offset
from app.recommend.endgame import AbyssPlan, HalfPlan, abyss_plan, parse_focus, theater_plan
from app.recommend.teams import Member, best_teams
from app.services.teams import candidate, enablers_map

router = APIRouter(prefix="/api")

DEFAULT_TRIAL_POWER = 0.8


def _local(value: Any, offset_hours: float) -> datetime:
    """A data time as server-local naive time (times with an offset are converted)."""
    t = _parse_time(value)
    if t.tzinfo is not None:
        t = t.astimezone(timezone(timedelta(hours=offset_hours))).replace(tzinfo=None)
    return t


def _days(delta: timedelta) -> float:
    return round(delta.total_seconds() / 86400, 2)


def _periods(rows: list[dict], now: datetime, offset: float) -> tuple[dict | None, dict | None]:
    """The period running now and the next one, each with its times made server-local."""
    current = upcoming = None
    for row in sorted(rows, key=lambda r: _local(r["start"], offset)):
        start, end = _local(row["start"], offset), _local(row["end"], offset)
        info = {
            **row,
            "start": start.isoformat(sep=" "),
            "end": end.isoformat(sep=" "),
            "days_left": _days(end - now),
            "days_until": _days(start - now),
        }
        if start <= now < end:
            current = info
        elif start > now and upcoming is None:
            upcoming = info
    return current, upcoming


def _half(h: HalfPlan | None, catalog: Catalog, members: dict[str, Member]):
    if h is None:
        return None
    return {
        "team": team_view(h.team, catalog, members),
        "fit_bonus": h.fit.bonus,
        "fit": h.fit.reasons,
    }


def _abyss_view(period: dict, members: list[Member], enablers, catalog: Catalog):
    floor12 = next((f for f in period.get("floors", []) if f["floor"] == 12), None)
    first = parse_focus((floor12 or {}).get("first_half") or [])
    second = parse_focus((floor12 or {}).get("second_half") or [])
    plan: AbyssPlan = abyss_plan(members, enablers, first, second)
    by_name = {m.name: m for m in members}
    return {
        **period,
        "plan": {
            "first": _half(plan.first, catalog, by_name),
            "second": _half(plan.second, catalog, by_name),
            "note": plan.note,
        },
    }


def _theater_view(
    season: dict, owned: list[Member], enablers, catalog: Catalog, rules: dict
) -> dict[str, Any]:
    trial_power = float(rules.get("trial_power", DEFAULT_TRIAL_POWER))
    trials: dict[str, Member] = {}
    for name in season.get("opening") or []:
        c = candidate(catalog, name)  # power is replaced by the trial's below
        if c is not None:
            trials[name] = replace(c, power=trial_power)
    plan = theater_plan(owned, season, rules.get("difficulties") or [], trials, enablers)

    by_name = {m.name: m for m in owned}
    in_cast = {m.name: m for m in plan.cast}
    trial_names = {n for n, m in in_cast.items() if not m.owned}

    def person(name: str) -> dict[str, Any]:
        m = by_name.get(name)
        return {
            **_member_view(name, catalog, {name: m} if m else {}),
            "level": m.level if m else None,
            "trial": name in trial_names,
        }

    everyone = {**by_name, **in_cast}
    return {
        **season,
        "opening": [person(n) for n in season.get("opening") or []],
        "special_guests": [person(n) for n in season.get("special_guests") or []],
        "difficulties": [
            {
                "name": d.name,
                "acts": d.acts,
                "needed": d.needed,
                "min_level": d.min_level,
                "have": d.have,
                "ok": d.ok,
                "level_up": [
                    {**_member_view(x["name"], catalog, everyone), "level": x["level"]}
                    for x in d.level_up
                ],
            }
            for d in plan.difficulties
        ],
        "cast_count": len(plan.cast),
        "teams": [team_view(t, catalog, everyone, trials=trial_names) for t in plan.teams],
        "missing_guests": plan.missing_guests,
    }


@router.get("/accounts/{uid}/endgame")
def endgame(account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request):
    snapshot = _snapshot(session, account)
    now = server_now(account.region)
    cache: dict = request.app.state.__dict__.setdefault("endgame_cache", {})
    key = (account.id, str(snapshot.fetched_at), now.strftime("%Y-%m-%d %H"), id(catalog))
    return kept(cache, key, lambda: _endgame(account, snapshot, catalog, now))


def _endgame(account, snapshot, catalog: Catalog, now: datetime) -> dict[str, Any]:
    members, _, _ = _members(snapshot, account, catalog)
    offset = utc_offset(account.region)
    data = catalog.endgame or {}
    rules = (catalog.endgame_rules or {}).get("theater") or {}
    enablers = enablers_map(catalog)
    by_name = {m.name: m for m in members}

    abyss_now, abyss_next = _periods(data.get("abyss") or [], now, offset)
    theater_now, theater_next = _periods(data.get("theater") or [], now, offset)
    onslaught_now, _ = _periods(data.get("onslaught") or [], now, offset)
    best = best_teams(members, enablers, k=1)

    result = {
        "server_time": now.isoformat(sep=" "),
        "abyss": {
            "current": _abyss_view(abyss_now, members, enablers, catalog) if abyss_now else None,
            "next": _abyss_view(abyss_next, members, enablers, catalog) if abyss_next else None,
        },
        "theater": {
            "current": _theater_view(theater_now, members, enablers, catalog, rules)
            if theater_now
            else None,
            "next": _theater_view(theater_next, members, enablers, catalog, rules)
            if theater_next
            else None,
            "opening_bonus": rules.get("opening_bonus"),
        },
        "onslaught": {
            **onslaught_now,
            "team": team_view(best[0], catalog, by_name) if best else None,
        }
        if onslaught_now
        else None,
    }
    return result
