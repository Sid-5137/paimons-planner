"""Team 2 for Spiral Abyss: the team for floor 12's second half. A character fights in only
one half, so Team 2 never shares a character with Team 1 (the player's current team), and its
suggestions come from the built characters Team 1 leaves, ranked for this period's half."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Response

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.endgame import _periods
from app.api.teams import CurrentTeamIn, _load, _rate, refuse_shared, team_view
from app.api.views import server_now
from app.gamedata.catalog import Catalog
from app.gamedata.regions import utc_offset
from app.recommend.build import grade_for
from app.recommend.endgame import Focus, HalfPlan, fit, parse_focus, second_team_options
from app.services.teams import candidate, enablers_map
from app.storage import repository as repo

router = APIRouter(prefix="/api")


def _second_half(account, catalog: Catalog) -> tuple[Focus, list[str] | None]:
    """What this Abyss period's floor 12 second half rewards, and its disorder text; an empty
    focus (and None) when no period is running in the game data."""
    now = server_now(account.region)
    periods = (catalog.endgame or {}).get("abyss") or []
    current, _ = _periods(periods, now, utc_offset(account.region))
    if current is None:
        return Focus(), None
    floor12 = next((f for f in current.get("floors", []) if f.get("floor") == 12), None)
    lines = list((floor12 or {}).get("second_half") or [])
    return parse_focus(lines), lines


def _option(h: HalfPlan, catalog: Catalog, everyone: dict) -> dict[str, Any]:
    view = {**team_view(h.team, catalog, everyone), "grade": grade_for(h.team.score)}
    return {"team": view, "fit": h.fit.reasons, "fit_bonus": h.fit.bonus}


def _view(account, session, catalog: Catalog, names: list[str] | None) -> dict[str, Any]:
    first = repo.current_team(session, account.id)
    out: dict[str, Any] = {"names": names, "first": first, "built": 0, "half": None}
    out["options"] = []
    try:
        _, members, _, _ = _load(session, account, catalog)
    except HTTPException:  # nothing synced yet
        return out
    focus, lines = _second_half(account, catalog)
    by_name = {m.name: m for m in members}
    out["built"] = sum(1 for m in members if m.power > 0)
    out["half"] = {"text": lines} if lines is not None else None
    options: list[HalfPlan] = []
    if first:
        options = second_team_options(members, enablers_map(catalog), set(first), focus)
        out["options"] = [_option(h, catalog, by_name) for h in options]
    if not names:
        return out
    try:
        rated = _rate(account, session, catalog, names, exclude=frozenset(first or ()))
    except HTTPException:  # a character no longer known
        return out
    team = tuple(by_name.get(n) or candidate(catalog, n, account.adventure_rank) for n in names)
    own = fit(tuple(m for m in team if m is not None), focus)
    value = rated["team"]["score"] + own.bonus
    better = next((h for h in options if h.value > value), None)
    return {
        **out,
        **rated,
        "fit": own.reasons,
        "fit_bonus": own.bonus,
        "better": {**_option(better, catalog, by_name), "delta": better.value - value}
        if better
        else None,
    }


@router.get("/accounts/{uid}/teams/second")
def second_team(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    return _view(account, session, catalog, repo.second_team(session, account.id))


@router.put("/accounts/{uid}/teams/second")
def set_second_team(
    body: CurrentTeamIn, account: AccountDep, session: SessionDep, catalog: CatalogDep
):
    refuse_shared(body.names, repo.current_team(session, account.id), "Team 1")
    _rate(account, session, catalog, body.names, owned_only=True)  # owned, four different
    repo.save_second_team(session, account.id, body.names)
    return _view(account, session, catalog, body.names)


@router.delete("/accounts/{uid}/teams/second", status_code=204)
def clear_second_team(account: AccountDep, session: SessionDep):
    repo.save_second_team(session, account.id, None)
    return Response(status_code=204)
