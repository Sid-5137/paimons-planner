"""Routes: best teams from the synced roster, and "what if X joins?"."""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.views import server_now
from app.gamedata.catalog import Catalog
from app.gamedata.regions import utc_offset
from app.pity.config import Track
from app.recommend.teams import Member, TeamResult, best_teams, what_if
from app.services.teams import candidate, enablers_map, roster_members
from app.storage import repository as repo

router = APIRouter(prefix="/api")


def _member_view(name: str, catalog: Catalog, members: dict[str, Member]) -> dict[str, Any]:
    item = catalog.items.get(name)
    m = members.get(name)
    return {
        "name": name,
        "icon": item.icon if item else None,
        "element": m.element if m else (item.element if item else None),
        "rarity": m.rarity if m else (item.rarity if item else 4),
        "owned": m.owned if m else False,
    }


def team_view(r: TeamResult | None, catalog: Catalog, members: dict[str, Member]):
    if r is None:
        return None
    return {
        "members": [_member_view(n, catalog, members) for n in r.members],
        "score": r.score,
        "label": r.label,
        "pros": r.pros,
        "cons": r.cons,
    }


def _current_banner_names(catalog: Catalog, region: str | None) -> list[str]:
    game = catalog.for_region(utc_offset(region))
    now = server_now(region)
    names: list[str] = []
    for track in (Track.CHARACTER, Track.CHRONICLED):
        for banner in game.active(track, now):
            for n in banner.featured5:
                item = catalog.items.get(n)
                if item and item.kind == "character" and n not in names:
                    names.append(n)
    return names


def _load(session, account, catalog: Catalog):
    snapshot = repo.get_roster(session, account.id)
    if snapshot is None:
        raise HTTPException(404, "No characters synced yet. Link your HoYoverse account first.")
    roster = json.loads(snapshot.data)
    members, _ = roster_members(catalog, roster, account.adventure_rank)
    return snapshot, members


@router.get("/accounts/{uid}/teams")
def teams(account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request):
    snapshot, members = _load(session, account, catalog)
    cache: dict = request.app.state.__dict__.setdefault("teams_cache", {})
    key = (account.id, str(snapshot.fetched_at))
    if key in cache:
        return cache[key]

    enablers = enablers_map(catalog)
    by_name = {m.name: m for m in members}
    owned = set(by_name)
    top = best_teams(members, enablers, k=5)

    banner_names = _current_banner_names(catalog, account.region)
    pool = [
        n
        for n, item in catalog.items.items()
        if item.kind == "character" and item.rarity == 5 and n not in owned
    ] + [n for n in banner_names if n not in owned]
    additions = []
    for name in dict.fromkeys(pool):
        cand = candidate(catalog, name)
        if cand is None:
            continue
        w = what_if(members, [cand], enablers)
        if w["after"] is None:
            continue
        additions.append(
            {
                **_member_view(name, catalog, {name: cand}),
                "delta": w["delta"],
                "replaces": w["replaced"],
                "on_banner": name in banner_names,
                "after": team_view(w["after"], catalog, {**by_name, name: cand}),
            }
        )
    additions.sort(key=lambda a: -a["delta"])
    best = [a for a in additions if a["delta"] > 0][:8]
    banner = [a for a in additions if a["on_banner"]]

    pair = None
    fresh = [n for n in banner_names if n not in owned]
    if len(fresh) >= 2:
        cands = [candidate(catalog, n) for n in fresh[:2]]
        w = what_if(members, [c for c in cands if c], enablers)
        if w["after"] is not None:
            pair = {
                "names": fresh[:2],
                "delta": w["delta"],
                "replaces": w["replaced"],
                "after": team_view(
                    w["after"], catalog, {**by_name, **{c.name: c for c in cands if c}}
                ),
            }

    result = {
        "fetched_at": str(snapshot.fetched_at),
        "teams": [team_view(t, catalog, by_name) for t in top],
        "best_additions": best,
        "current_banner": banner,
        "banner_pair": pair,
    }
    cache.clear()  # one roster at a time is plenty
    cache[key] = result
    return result


@router.get("/accounts/{uid}/teams/whatif")
def teams_what_if(
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    names: Annotated[list[str], Query(max_length=2)],
):
    _, members = _load(session, account, catalog)
    by_name = {m.name: m for m in members}
    cands = []
    for n in names[:2]:
        c = by_name.get(n) or candidate(catalog, n)
        if c is None:
            raise HTTPException(404, f"Unknown character: {n}")
        cands.append(c)
    w = what_if(members, cands, enablers_map(catalog))
    everyone = {**by_name, **{c.name: c for c in cands}}
    return {
        "before": team_view(w["before"], catalog, everyone),
        "after": team_view(w["after"], catalog, everyone),
        "delta": w["delta"],
        "replaces": w["replaced"],
    }


@router.get("/catalog/characters")
def catalog_characters(catalog: CatalogDep):
    chars = [i for i in catalog.items.values() if i.kind == "character"]
    chars.sort(key=lambda i: (-i.rarity, i.name))
    return [
        {"name": i.name, "element": i.element, "rarity": i.rarity, "icon": i.icon} for i in chars
    ]
