"""Routes: best teams from the synced roster, and "what if X joins?"."""

from __future__ import annotations

import asyncio
import json
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import replace
from threading import Lock
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.views import server_now
from app.gamedata.catalog import Catalog
from app.gamedata.regions import utc_offset
from app.pity.config import Track
from app.recommend.build import grade_for, level_cap
from app.recommend.teams import (
    INTERFERES,
    ROLE_NEEDS,
    Member,
    TeamResult,
    best_by_reaction,
    best_swaps,
    best_teams,
    focused_teams,
    main_damage_dealer,
    reaction_by_name,
    score_team,
    team_jobs,
    teams_with_roles,
    what_if,
)
from app.services import linking
from app.services.played import rate_played
from app.services.teams import candidate, enablers_map, potential_members, roster_members
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import as_utc

router = APIRouter(prefix="/api")


def _member_view(
    name: str,
    catalog: Catalog,
    members: dict[str, Member],
    trials: frozenset[str] | set[str] = frozenset(),
) -> dict[str, Any]:
    item = catalog.items.get(name)
    m = members.get(name)
    return {
        "name": name,
        "icon": (m.icon if m else None) or (item.icon if item else None),
        "element": m.element if m else (item.element if item else None),
        "rarity": m.rarity if m else (item.rarity if item else 4),
        "owned": m.owned if m else False,
        "level": m.level if m and m.level else None,
        "trial": name in trials,
    }


def team_view(
    r: TeamResult | None,
    catalog: Catalog,
    members: dict[str, Member],
    trials: frozenset[str] | set[str] = frozenset(),
    target_level: int | None = None,
):
    """A team for the UI. `target_level`: the level these members are imagined at."""
    if r is None:
        return None
    views = [_member_view(n, catalog, members, trials) for n in r.members]
    if target_level:
        for v in views:
            if v["owned"] and (v["level"] or 0) < target_level:
                v["target_level"] = target_level
    return {
        "members": views,
        "score": r.score,
        "label": r.label,
        "pros": r.pros,
        "cons": r.cons,
    }


CACHE_SIZE = 64  # accounts whose results stay computed (the oldest is dropped first)


_REMEMBER_LOCK = Lock()  # requests run in worker threads


def remember(cache: dict, key, value) -> None:
    with _REMEMBER_LOCK:
        cache[key] = value
        while len(cache) > CACHE_SIZE:
            cache.pop(next(iter(cache)))


def kept(cache: dict, key, compute: Callable[[], Any]) -> Response:
    """The JSON answer for `key`, worked out and encoded (exactly as FastAPI would encode
    the returned value) the first time, then served from `cache` as it is."""
    body = cache.get(key)
    if body is None:
        body = JSONResponse(jsonable_encoder(compute())).body
        remember(cache, key, body)
    return Response(body, media_type="application/json")


def _current_banner_names(
    catalog: Catalog, region: str | None, *, chronicled: bool = True
) -> list[str]:
    """Characters featured right now: each character event banner's 5★ and 4★s, and (unless
    `chronicled` is off) the Chronicled Wish's 5★s."""
    game = catalog.for_region(utc_offset(region))
    now = server_now(region)
    names: list[str] = []
    for track in (Track.CHARACTER, Track.CHRONICLED) if chronicled else (Track.CHARACTER,):
        for banner in game.active(track, now):
            featured = banner.featured5 + (banner.featured4 if track is Track.CHARACTER else ())
            for n in featured:
                item = catalog.items.get(n)
                if item and item.kind == "character" and n not in names:
                    names.append(n)
    return names


def _snapshot(session, account):
    snapshot = repo.current_roster(session, account.id)
    if snapshot is None:
        raise HTTPException(404, "No characters synced yet. Link your HoYoverse account first.")
    return snapshot


MEMBERS_KEPT = 16  # roster snapshots whose members stay worked out, per catalog


def _members(snapshot, account, catalog: Catalog):
    """(team members, roster, build checks) for a roster snapshot. Kept on the catalog (so
    a game-data update starts afresh) until a sync saves a new snapshot or the Adventure
    Rank changes; each caller gets its own lists, and only reads what's in them."""
    key = (snapshot.account_id, snapshot.source, str(snapshot.fetched_at), account.adventure_rank)
    kept: OrderedDict = catalog._memo.setdefault("members", OrderedDict())
    with _REMEMBER_LOCK:
        hit = kept.get(key)
        if hit is not None:
            kept.move_to_end(key)
    if hit is None:
        roster = json.loads(snapshot.data)
        members, checks = roster_members(catalog, roster, account.adventure_rank)
        hit = (members, roster, checks)
        with _REMEMBER_LOCK:
            kept[key] = hit
            while len(kept) > MEMBERS_KEPT:
                kept.popitem(last=False)
    members, roster, checks = hit
    return list(members), list(roster), dict(checks)


def _load(session, account, catalog: Catalog):
    snapshot = _snapshot(session, account)
    return (snapshot, *_members(snapshot, account, catalog))


def _roster_view(catalog: Catalog, roster, members: list[Member], checks) -> list[dict[str, Any]]:
    """Owned characters with level and build grade; `ready` = levelled and geared enough to use."""
    power = {m.name: m.power for m in members}
    out = []
    for c in roster:
        check = checks[c["name"]]
        out.append(
            {
                "name": c["name"],
                "icon": catalog.character_icons(c["name"], c.get("id"))[0],
                "element": c["element"],
                "rarity": c["rarity"],
                "level": c["level"],
                "constellation": c["constellation"],
                "status": check.status,
                "grade": check.grade,
                "ready": check.status in ("building", "built") and power[c["name"]] > 0,
            }
        )
    out.sort(key=lambda r: (-r["level"], -r["rarity"], r["name"]))
    return out


POTENTIAL_TEAMS = 3


def _potential(members: list[Member], adventure_rank: int | None, enablers, catalog: Catalog):
    """Best teams if every character you own were built well for your Adventure Rank, and
    who to build first to get there (in the most of those teams, furthest behind)."""
    cap = level_cap(adventure_rank)
    imagined = potential_members(members, adventure_rank)
    teams = best_teams(imagined, enablers, k=POTENTIAL_TEAMS, pool_limit=len(imagined))
    now = {m.name: m for m in members}
    later = {m.name: m for m in imagined}
    uses: dict[str, int] = {}
    for t in teams:
        for n in t.members:
            uses[n] = uses.get(n, 0) + 1
    behind = sorted(
        (n for n in uses if later[n].power - now[n].power > 0.05),
        key=lambda n: (-uses[n], now[n].power - later[n].power),
    )
    return {
        "adventure_rank": adventure_rank,
        "level_cap": cap,
        "teams": [team_view(t, catalog, now, target_level=cap) for t in teams],
        "build_next": [
            {
                **_member_view(n, catalog, now),
                "power": now[n].power,
                "potential": later[n].power,
                "teams": uses[n],
            }
            for n in behind[:6]
        ],
    }


@router.get("/accounts/{uid}/teams")
def teams(account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request):
    return teams_response(account, session, catalog, request)


def teams_response(account, session, catalog: Catalog, request: Request) -> Response:
    """The Teams page's numbers as JSON (404 without a synced roster), kept per roster."""
    snapshot = _snapshot(session, account)
    cache: dict = request.app.state.__dict__.setdefault("teams_cache", {})
    # The banners change with the phase, so they're part of the key.
    key = (account.id, str(snapshot.fetched_at), *_current_banner_names(catalog, account.region))
    return kept(cache, key, lambda: _teams(account, snapshot, catalog))


def _teams(account, snapshot, catalog: Catalog) -> dict[str, Any]:
    members, roster, checks = _members(snapshot, account, catalog)
    enablers = enablers_map(catalog)
    by_name = {m.name: m for m in members}
    owned = set(by_name)
    top = best_teams(members, enablers, k=5)
    base = top[0] if top else None  # the current best team, worked out once

    banner_names = _current_banner_names(catalog, account.region)
    pool = [
        n
        for n, item in catalog.items.items()
        if item.kind == "character" and item.rarity == 5 and n not in owned
    ] + [n for n in banner_names if n not in owned]
    additions = []
    for name in dict.fromkeys(pool):
        cand = candidate(catalog, name, account.adventure_rank)
        if cand is None:
            continue
        w = what_if(members, [cand], enablers, before=base)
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
    best = [a for a in additions if a["delta"] > 0 and a["rarity"] == 5][:8]
    banner = sorted(
        (a for a in additions if a["on_banner"]), key=lambda a: (-a["rarity"], -a["delta"])
    )
    event_names = _current_banner_names(catalog, account.region, chronicled=False)
    # Featured characters you have already: another copy is a constellation (not rated).
    banner_owned = [_member_view(n, catalog, by_name) for n in event_names if n in owned]

    # Everyone new on the character banners at once: the best team from your characters
    # plus all of them, using whoever fits (pulling for the 5★ brings 4★s along).
    everyone = None
    fresh = [n for n in event_names if n not in owned]
    cands = [c for c in (candidate(catalog, n, account.adventure_rank) for n in fresh) if c]
    if len(cands) >= 2:
        found = best_teams(members + cands, enablers, k=1)
        if found:
            after = found[0]
            everyone = {
                "names": [c.name for c in cands],
                "used": [n for n in after.members if n in fresh],
                "delta": after.score - (base.score if base else 0),
                "replaces": [n for n in (base.members if base else ()) if n not in after.members],
                "after": team_view(after, catalog, {**by_name, **{c.name: c for c in cands}}),
            }

    by_reaction = [
        {
            "key": r.name,
            "reaction": r.shown,
            "weight": r.weight,
            "special": r.converter,
            "team": {**team_view(t, catalog, by_name), "grade": grade_for(t.score)},
        }
        for r, t in best_by_reaction(members, enablers)
    ]

    result = {
        "by_reaction": by_reaction,
        "potential": _potential(members, account.adventure_rank, enablers, catalog),
        "fetched_at": str(snapshot.fetched_at),
        "teams": [team_view(t, catalog, by_name) for t in top],
        "best_additions": best,
        "current_banner": banner,
        "banner_owned": banner_owned,
        "banner_all": everyone,
        "roster": _roster_view(catalog, roster, members, checks),
    }
    return result


@router.get("/accounts/{uid}/teams/whatif")
def teams_what_if(
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    names: Annotated[list[str], Query(max_length=2)],
):
    _, members, _, _ = _load(session, account, catalog)
    by_name = {m.name: m for m in members}
    cands = []
    for n in names[:2]:
        c = by_name.get(n) or candidate(catalog, n, account.adventure_rank)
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


CUSTOM_POOL_LIMIT = 18  # C(18, 4) = 3060 teams to score: instant
UNBUILT_POWER = 0.02  # an unbuilt character you picked yourself can fill a slot, but ranks last


@router.get("/accounts/{uid}/teams/custom")
def teams_custom(
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    names: Annotated[list[str], Query(max_length=200)],
    around: Annotated[list[str], Query(max_length=3)] = [],  # noqa: B006 (FastAPI query default)
    needs: Annotated[list[str], Query(max_length=4)] = [],  # noqa: B006
):
    """Best teams using only the characters you picked, optionally built around 1-3 of them
    and with someone for each role in `needs` (healer, shielder, buffer, battery)."""
    bad = [n for n in needs if n not in ROLE_NEEDS]
    if bad:
        raise HTTPException(400, f"Unknown role: {bad[0]}.")
    _, members, _, _ = _load(session, account, catalog)
    by_name = {m.name: m for m in members}
    unknown = [n for n in [*names, *around] if n not in by_name]
    if unknown:
        raise HTTPException(400, f"Not in your synced characters: {', '.join(unknown[:3])}.")
    picked = [
        m if m.power > 0 else replace(m, power=UNBUILT_POWER)
        for m in (by_name[n] for n in dict.fromkeys([*names, *around]))
    ]
    if len(picked) < 4:
        raise HTTPException(400, "Pick at least 4 characters.")
    must = tuple(m for m in picked if m.name in set(around))
    if needs:
        top = teams_with_roles(
            picked, enablers_map(catalog), tuple(dict.fromkeys(needs)), k=3, must=must
        )
    else:
        top = best_teams(
            picked, enablers_map(catalog), k=3, must=must, pool_limit=CUSTOM_POOL_LIMIT
        )
    everyone = {m.name: m for m in picked}
    return {
        "teams": [team_view(t, catalog, everyone) for t in top],
        "pool_capped": len(picked) - len(must) > CUSTOM_POOL_LIMIT,
    }


@router.get("/catalog/characters")
def catalog_characters(catalog: CatalogDep):
    chars = [i for i in catalog.items.values() if i.kind == "character"]
    chars.sort(key=lambda i: (-i.rarity, i.name))
    return [
        {
            "name": i.name,
            "element": i.element,
            "rarity": i.rarity,
            "icon": i.icon,
            "weapon_type": i.weapon_type,
            "release": i.release,
        }
        for i in chars
    ]


# --- Teams you played (Battle Chronicle) and "rate any team" -------------------------------

PLAYED_MAX_AGE_SECONDS = 6 * 3600  # syncs refresh it too


@router.get("/accounts/{uid}/teams/played")
async def teams_played(
    account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request
):
    """The teams taken into Spiral Abyss, Imaginarium Theater and Stygian Onslaught, each
    rated, with the best swap from your characters."""
    from datetime import UTC, datetime

    row = repo.get_played(session, account.id)
    fetched = as_utc(row.fetched_at) if row else None
    stale = (
        fetched is None or (datetime.now(UTC) - fetched).total_seconds() > PLAYED_MAX_AGE_SECONDS
    )
    box = request.app.state.secret_box
    if stale and account.link_id and box is not None:
        await linking.refresh_played(get_engine(), box, account.profile_id, account.uid)
        session.expire_all()
        row = repo.get_played(session, account.id)
    linked = account.link_id is not None
    snapshot = repo.current_roster(session, account.id)
    if row is None or snapshot is None:
        return {"linked": linked, "available": False}
    members, _, _ = _members(snapshot, account, catalog)
    played = json.loads(row.data)

    def view(r: TeamResult, everyone: dict[str, Member], trials: set[str]):
        return team_view(r, catalog, everyone, trials)

    rated = await asyncio.to_thread(
        rate_played,
        played,
        catalog,
        members,
        enablers_map(catalog),
        account.adventure_rank,
        view,
    )
    return {"linked": linked, "available": True, **rated}


def _rate(
    account,
    session,
    catalog: Catalog,
    names: list[str],
    owned_only: bool = False,
    exclude: frozenset[str] = frozenset(),
):
    """Four characters rated (ones you don't own as if built, unless `owned_only`), with the
    best swaps from your characters, never bringing in `exclude` (the other Abyss team)."""
    _, members, _, _ = _load(session, account, catalog)
    by_name = {m.name: m for m in members}
    if len(names) != 4 or len(set(names)) != 4:
        raise HTTPException(400, "Pick 4 different characters.")
    team = []
    for n in names:
        m = by_name.get(n)
        if m is None and owned_only:
            raise HTTPException(400, f"{n} isn't in your synced characters.")
        m = m or candidate(catalog, n, account.adventure_rank)
        if m is None:
            raise HTTPException(404, f"Unknown character: {n}")
        team.append(m)
    enablers = enablers_map(catalog)
    result = score_team(tuple(team), enablers)
    everyone = {**by_name, **{m.name: m for m in team}}
    swaps = best_swaps(tuple(team), members, enablers, exclude=exclude, k=3)
    return {
        "team": {**team_view(result, catalog, everyone), "grade": grade_for(result.score)},
        "swaps": [
            {
                "out": s["out"],
                "in": s["in"],
                "delta": s["delta"],
                "after": {
                    **team_view(s["after"], catalog, everyone),
                    "grade": grade_for(s["after"].score),
                },
            }
            for s in swaps
        ],
    }


@router.get("/accounts/{uid}/teams/rate")
def teams_rate(
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    names: Annotated[list[str], Query(max_length=4)],
):
    """Any four characters rated (ones you don't own as if built), with the best swaps."""
    return _rate(account, session, catalog, names)


@router.get("/accounts/{uid}/teams/with/{name}")
def teams_with(name: str, account: AccountDep, session: SessionDep, catalog: CatalogDep):
    """The best teams from your characters that include this one, and what they do there."""
    _, members, _, _ = _load(session, account, catalog)
    by_name = {m.name: m for m in members}
    me = by_name.get(name)
    if me is None:
        raise HTTPException(404, f"{name} isn't in your synced characters.")
    if me.power <= 0:
        me = replace(me, power=UNBUILT_POWER)
    top = best_teams(members, enablers_map(catalog), k=3, must=(me,), pool_limit=CUSTOM_POOL_LIMIT)
    everyone = {**by_name, me.name: me}
    out = []
    for t in top:
        team = tuple(everyone[n] for n in t.members)
        carry = main_damage_dealer(team)
        role = catalog.role_for(me.name, me.element)
        out.append(
            {
                **team_view(t, catalog, everyone),
                "grade": grade_for(t.score),
                "carry": carry,
                "role_here": "Main damage dealer" if carry == me.name else role.name,
            }
        )
    return {"name": name, "teams": out}


# --- Teams built around one reaction ------------------------------------------------------

# What a team built around a reaction needs, in our own words (docs/research/reactions.md);
# reactions not listed get lines made from their facts (reaction_needs).
REACTION_NEEDS = {
    "Stellar-Swirl": [
        "A converter, so Anemo swirling Cryo becomes Stellar Swirl.",
        "An Anemo character to swirl, best on the field.",
        "Cryo on enemies, and Elemental Mastery: Stellar damage runs on EM.",
        "No Electro or Pyro: they take the Cryo away.",
    ],
    "Stellar-Conduct": [
        "A converter, so Electro meeting Cryo becomes Stellar-Conduct.",
        "Electro and Cryo applied steadily, ideally from off the field.",
        "No Anemo, Pyro or Hydro: they take the Cryo or Electro away.",
    ],
    "Lunar-Charged": [
        "A converter, so Electro meeting Hydro becomes Lunar-Charged.",
        "Electro and Hydro applied steadily: damage from several characters adds up.",
        "No Pyro, Cryo or Dendro: they take the Electro or Hydro away.",
    ],
}
UPGRADES_SHOWN = 3


def _and(items, word: str = "and") -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {word} " + items[-1]


def reaction_needs(r) -> list[str]:
    if r.name in REACTION_NEEDS:
        return REACTION_NEEDS[r.name]
    out = []
    elements = sorted(r.elements)
    if r.converter:
        out.append(f"A converter, so {_and(elements)} make {r.shown}.")
    if r.carry:
        out.append(
            f"A {' or '.join(r.carry)} main damage dealer, with the other element applied from "
            "off the field."
        )
    elif not r.converter:
        out.append(f"{_and(elements)} in the team.")
    away = sorted(INTERFERES.get(r.name, ()))
    if away:
        out.append(f"No {_and(away, 'or')}: they use up what {r.shown} needs.")
    return out


@router.get("/accounts/{uid}/teams/focus")
def teams_focus(
    reaction: str, account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request
):
    """Your best teams built around one reaction, what each member does there, and who you
    don't have built yet would lift it most."""
    r = reaction_by_name(reaction)
    if r is None or r.name in ("Swirl", "Crystallize"):
        raise HTTPException(400, "Pick a reaction a team can be built around.")
    snapshot = _snapshot(session, account)
    current = repo.current_team(session, account.id)
    cache: dict = request.app.state.__dict__.setdefault("teams_cache", {})
    key = ("focus", r.name, account.id, str(snapshot.fetched_at), tuple(current or ()))
    return kept(cache, key, lambda: _focus(account, snapshot, catalog, current, r))


def _focus(account, snapshot, catalog: Catalog, current: list[str] | None, r) -> dict[str, Any]:
    members, _, _ = _members(snapshot, account, catalog)
    enablers = enablers_map(catalog)
    by_name = {m.name: m for m in members}
    built = {m.name for m in members if m.power > 0}
    mine = [by_name[n] for n in current or [] if n in by_name]
    reaction = r.name
    teams = focused_teams(members, enablers, reaction, k=2)

    def view(t: TeamResult, everyone: dict[str, Member]):
        jobs = team_jobs(tuple(everyone[n] for n in t.members), reaction)
        return {**team_view(t, catalog, everyone), "grade": grade_for(t.score), "jobs": jobs}

    best = teams[0].score if teams else 0
    # Characters made for this reaction that you don't have built: how much each would
    # lift your best team built around it (as if pulled and built for your AR).
    upgrades = []
    for item in catalog.items.values():
        kit_team = (item.kit or {}).get("team") or {}
        made_for = reaction in kit_team.get("enables", []) or reaction in kit_team.get(
            "wants_reactions", []
        )
        if item.kind != "character" or not made_for or item.name in built:
            continue
        extra = candidate(catalog, item.name, account.adventure_rank)
        if extra is None:
            continue
        pool = [m for m in members if m.name != item.name] + [extra]
        after = focused_teams(pool, enablers, reaction, k=1)
        if after and item.name in after[0].members and after[0].score > best:
            everyone = {**by_name, extra.name: extra}
            upgrades.append(
                {
                    "name": item.name,
                    "icon": item.icon,
                    "rarity": item.rarity,
                    "element": item.element,
                    "converter": reaction in kit_team.get("enables", []),
                    "delta": after[0].score - best,
                    "after": view(after[0], everyone),
                }
            )
    upgrades.sort(key=lambda u: -u["delta"])
    yours = None
    if len(mine) == 4:
        t = score_team(tuple(mine), enablers)
        if t.label == r.shown:
            yours = view(t, by_name)
    return {
        "reaction": reaction,
        "shown": r.shown,
        "needs": reaction_needs(r),
        "converters": enablers.get(reaction, []),
        "teams": [view(t, by_name) for t in teams],
        "yours": yours,
        "upgrades": upgrades[:UPGRADES_SHOWN],
    }


# --- The team you play now (HoYoLAB doesn't share the in-game party, so you pick it) -----


class CurrentTeamIn(BaseModel):
    names: list[str] = Field(min_length=4, max_length=4)


def refuse_shared(names: list[str], other: list[str] | None, other_label: str) -> None:
    """Team 1 and Team 2 fight different Abyss halves: a character can't be in both."""
    shared = [n for n in names if n in (other or [])]
    if shared:
        raise HTTPException(400, f"{shared[0]} is already in {other_label}.")


@router.get("/accounts/{uid}/teams/current")
def current_team(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    names = repo.current_team(session, account.id)
    second = repo.second_team(session, account.id)
    if not names:
        return {"names": None, "second": second}
    try:
        rated = _rate(account, session, catalog, names, exclude=frozenset(second or ()))
        return {"names": names, "second": second, **rated}
    except HTTPException:  # no roster any more, or a character no longer known
        return {"names": names, "second": second}


@router.put("/accounts/{uid}/teams/current")
def set_current_team(
    body: CurrentTeamIn, account: AccountDep, session: SessionDep, catalog: CatalogDep
):
    second = repo.second_team(session, account.id)
    refuse_shared(body.names, second, "Team 2")
    rated = _rate(
        account, session, catalog, body.names, owned_only=True, exclude=frozenset(second or ())
    )
    repo.save_current_team(session, account.id, body.names)
    return {"names": body.names, "second": second, **rated}


@router.delete("/accounts/{uid}/teams/current", status_code=204)
def clear_current_team(account: AccountDep, session: SessionDep):
    repo.save_current_team(session, account.id, None)
