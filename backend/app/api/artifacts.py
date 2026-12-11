"""Routes: artifact ratings, "who should wear what", and GOOD inventory import."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.teams import _members, kept
from app.recommend.artifacts import (
    SLOT_NAME,
    Piece,
    from_hoyolab,
    optimize,
    piece_value,
    rate,
    same_weights,
    set_bonus,
    verdict,
    weights,
)
from app.recommend.build import STAT_LABEL, Profile
from app.recommend.teams import best_teams
from app.services.teams import enablers_map
from app.sources.common import SourceError
from app.sources.good import Inventory, parse_good
from app.storage import repository as repo
from app.storage.models import utc_iso

router = APIRouter(prefix="/api")

MAX_CHARACTERS = 16  # characters the optimizer dresses, most important first
SHOWN_VERDICTS = 40
VERDICT_ORDER = {"keep": 0, "level": 1, "fodder": 2}


def _inventory(row) -> tuple[Inventory | None, Any]:
    return (Inventory.from_json(row.data), row.fetched_at) if row else (None, None)


# Artifact icons are the set's icon with a per-slot number: UI_RelicIcon_<set>_<n>.
SLOT_ICON = {1: 4, 2: 2, 3: 5, 4: 1, 5: 3}


def _piece_view(p: Piece, profile: Profile | None, set_icons: dict[str, str]) -> dict[str, Any]:
    r = rate(p, profile) if profile else None
    base = set_icons.get(p.set)
    return {
        "id": p.id,
        "icon": f"{base.rsplit('_', 1)[0]}_{SLOT_ICON[p.slot]}" if base else None,
        "slot": p.slot,
        "slot_name": SLOT_NAME[p.slot],
        "set": p.set,
        "rarity": p.rarity,
        "level": p.level,
        "main": STAT_LABEL.get(p.main, p.main),
        "subs": [
            {"stat": STAT_LABEL.get(k, k), "value": v, "useful": bool(r and k in r.useful)}
            for k, v in p.subs
        ],
        "location": p.location,
        "grade": r.grade if r else None,
        "rolls": r.rolls if r else None,
        "projected": r.projected if r else None,
        "main_ok": r.main_ok if r else None,
    }


def _order(members, checks, enablers) -> list[str]:
    """Characters most worth dressing first: your best teams, then by strength."""
    order: list[str] = []
    for t in best_teams(members, enablers, k=3):
        order += [n for n in t.members if n not in order]
    rest = sorted(
        (
            m
            for m in members
            if m.name not in order and checks[m.name].status in ("building", "built")
        ),
        key=lambda m: -m.power,
    )
    return (order + [m.name for m in rest])[:MAX_CHARACTERS]


@router.post("/accounts/{uid}/good")
def import_good(  # not async: a big inventory takes a moment, off the event loop
    account: AccountDep, session: SessionDep, catalog: CatalogDep, file: UploadFile
):
    raw = file.file.read()
    names = lambda kind: [i.name for i in catalog.items.values() if i.kind == kind]  # noqa: E731
    try:
        inv = parse_good(
            raw, names("character"), names("weapon"), [s["name"] for s in catalog.artifact_sets]
        )
    except SourceError as exc:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=400)
    repo.save_roster(session, account.id, "good", inv.to_json())
    return {
        "characters": len(inv.characters),
        "weapons": len(inv.weapons),
        "artifacts": len(inv.artifacts),
        "unknown": inv.unknown,
    }


@router.delete("/accounts/{uid}/good")
def forget_good(account: AccountDep, session: SessionDep):
    repo.delete_roster(session, account.id, "good")
    return {"ok": True}


@router.get("/accounts/{uid}/artifacts")
def artifacts(account: AccountDep, session: SessionDep, catalog: CatalogDep, request: Request):
    snapshot = repo.current_roster(session, account.id)
    if snapshot is None:
        raise HTTPException(404, "No characters synced yet. Link your HoYoverse account first.")
    good_at = repo.roster_fetched_at(session, account.id, "good")
    # The answer depends only on these (no clock), so it's kept until one of them changes:
    # a sync or GOOD import saves a new snapshot time, a game-data update a new catalog.
    cache: dict = request.app.state.__dict__.setdefault("artifacts_cache", {})
    key = (
        account.id,
        snapshot.source,
        str(snapshot.fetched_at),
        str(good_at) if good_at else None,
        account.adventure_rank,
        id(catalog),
    )
    return kept(cache, key, lambda: _artifacts(session, account, snapshot, catalog))


def _artifacts(session, account, snapshot, catalog) -> dict[str, Any]:
    good = repo.get_roster(session, account.id, source="good")
    members, roster, checks = _members(snapshot, account, catalog)
    element = {c["name"]: c["element"] for c in roster}
    profiles = {name: catalog.profile_for(name, el) for name, el in element.items()}
    icons = {m.name: m.icon for m in members}
    inv, imported_at = _inventory(good)
    set_icons = {s["name"]: s["icon"] for s in catalog.artifact_sets if s.get("icon")}

    # Every piece we know of: the whole inventory from a GOOD file, else what's equipped.
    if inv is not None:
        pieces = inv.artifacts
    else:
        pieces = [from_hoyolab(a, c["name"]) for c in roster for a in c.get("artifacts") or []]
    worn: dict[str, dict[int, Piece]] = {}
    for p in pieces:
        if p.location:
            worn.setdefault(p.location, {})[p.slot] = p

    order = _order(members, checks, enablers_map(catalog))
    after = optimize([(n, profiles[n]) for n in order], pieces)

    def total(name: str, worn: dict[int, Piece]) -> float:
        w = weights(profiles[name])
        return sum(piece_value(p, profiles[name], w) for p in worn.values()) + set_bonus(
            list(worn.values()), profiles[name]
        )

    characters = []
    for name in order:
        profile = profiles[name]
        now = worn.get(name, {})
        views = [_piece_view(now[s], profile, set_icons) if s in now else None for s in SLOT_NAME]
        rated = [(s, now[s], rate(now[s], profile)) for s in SLOT_NAME if s in now]
        # Weakest first: a wrong main stat, then the lowest rarity, then the fewest good rolls.
        weakest = min(
            rated, key=lambda x: (x[2].main_ok, x[1].rarity, x[2].projected), default=None
        )
        changes = []
        for slot, p in sorted(after.get(name, {}).items()):
            if now.get(slot) is None or now[slot].id != p.id:
                changes.append(
                    {
                        "slot_name": SLOT_NAME[slot],
                        "piece": _piece_view(p, profile, set_icons),
                        "from": p.location,  # None: from your bag
                        "replaces": _piece_view(now[slot], profile, set_icons)
                        if slot in now
                        else None,
                    }
                )
        characters.append(
            {
                "name": name,
                "icon": icons.get(name),
                "element": element[name],
                "pieces": views,
                "empty_slots": [SLOT_NAME[s] for s in SLOT_NAME if s not in now],
                "weakest": {
                    "slot_name": SLOT_NAME[weakest[0]],
                    "grade": weakest[2].grade,
                    "rarity": weakest[1].rarity,
                    "main_ok": weakest[2].main_ok,
                }
                if weakest
                else None,
                "value": round(total(name, now), 1),
                "best_value": round(total(name, after.get(name, {})), 1),
                "changes": changes,
                "sets": list(profile.sets),
            }
        )

    # Every spare piece gets a verdict (for the counts and the order); only the ones shown
    # are turned into views.
    judged: list[tuple[Piece, dict[str, Any]]] = []
    if inv is not None:
        candidates = [(n, profiles[n]) for n in order]
        candidate_weights, projections = same_weights(candidates), {}
        for p in sorted(
            (p for p in inv.artifacts if not p.location), key=lambda p: (-p.rarity, -p.level)
        ):
            judged.append((p, verdict(p, candidates, candidate_weights, projections)))
    counts = {k: sum(1 for _, v in judged if v["verdict"] == k) for k in VERDICT_ORDER}
    judged.sort(key=lambda pv: (VERDICT_ORDER[pv[1]["verdict"]], -pv[0].rarity))
    spare = [
        {**_piece_view(p, profiles.get(v["for"]) if v["for"] else None, set_icons), **v}
        for p, v in judged[:SHOWN_VERDICTS]
    ]

    return {
        "source": "good" if inv else "hoyolab",
        "good": {
            "imported_at": utc_iso(imported_at),
            "source": inv.source,
            "artifacts": len(inv.artifacts),
            "unknown": inv.unknown,
        }
        if inv
        else None,
        "characters": characters,
        "spare": spare,
        "spare_counts": counts,
    }
