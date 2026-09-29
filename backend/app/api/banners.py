"""Routes: current and upcoming banners, projected version dates, and the wishlist."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.views import banner_view, server_now
from app.gamedata.regions import utc_offset
from app.pity.config import Track
from app.pity.schedule import project_versions
from app.storage import repository as repo
from app.storage.models import WishlistEntry

router = APIRouter(prefix="/api")


def _version_key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split(".") if p.isdigit())


@router.get("/accounts/{uid}/schedule")
def schedule(account: AccountDep, catalog: CatalogDep):
    game = catalog.for_region(utc_offset(account.region))
    now = server_now(account.region)
    current, upcoming = [], []
    for track in (Track.CHARACTER, Track.WEAPON, Track.CHRONICLED):
        for b in game.active(track, now):
            current.append(banner_view(b, catalog, now, None))
    for spec in catalog.banners:
        b = game.banner(spec.id)
        if b is not None and b.start > now:
            upcoming.append(banner_view(b, catalog, now, None))
    upcoming.sort(key=lambda b: b["start"])

    # Project from the newest phase-1 banner we know about.
    phase_ones = [s for s in catalog.banners if s.phase == 1 and s.gacha_type == "301"]
    latest = max(phase_ones, key=lambda s: _version_key(s.version), default=None)
    projected = []
    if latest is not None:
        start = game.local(latest.start)
        # Phase 2 opens one minute after phase 1 ends, at a fixed server-local time.
        phase2_after = game.local(latest.end) + timedelta(minutes=1) - start
        if not timedelta(days=15) < phase2_after < timedelta(days=25):
            phase2_after = timedelta(days=21)
        for v in project_versions(latest.version, start, phase2_after=phase2_after):
            projected.append(
                {
                    "version": v.version,
                    "phase1_start": v.phase1_start.isoformat(sep=" "),
                    "phase2_start": v.phase2_start.isoformat(sep=" "),
                    "end": v.end.isoformat(sep=" "),
                    "days_until_phase1": round((v.phase1_start - now).total_seconds() / 86400, 1),
                    "days_until_phase2": round((v.phase2_start - now).total_seconds() / 86400, 1),
                    "announced": any(s.version == v.version for s in catalog.banners),
                }
            )
    return {
        "server_time": now.isoformat(sep=" "),
        "current": current,
        "upcoming": upcoming,
        "projected": projected,
        "note": "Future dates follow the 42-day version cycle. Which characters appear is only "
        "known once HoYoverse announces it.",
    }


class WishlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    copies: int = Field(default=1, ge=1, le=7)
    target_label: str | None = Field(default=None, max_length=80)
    target_date: datetime | None = None


def _entry_view(e: WishlistEntry, catalog, now: datetime) -> dict:
    item = catalog.items.get(e.name)
    return {
        "id": e.id,
        "name": e.name,
        "kind": e.kind,
        "copies": e.copies,
        "icon": item.icon if item else None,
        "rarity": item.rarity if item else None,
        "element": item.element if item else None,
        "target_label": e.target_label,
        "target_date": e.target_date.isoformat(sep=" ") if e.target_date else None,
        "days_left": round((e.target_date - now).total_seconds() / 86400, 1)
        if e.target_date
        else None,
    }


@router.get("/accounts/{uid}/wishlist")
def get_wishlist(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    now = server_now(account.region)
    return [_entry_view(e, catalog, now) for e in repo.wishlist(session, account.id)]


@router.post("/accounts/{uid}/wishlist", status_code=201)
def add_to_wishlist(
    body: WishlistIn, account: AccountDep, session: SessionDep, catalog: CatalogDep
):
    item = catalog.items.get(body.name)
    if item is None or item.kind not in ("character", "weapon") or item.rarity < 4:
        raise HTTPException(400, "Pick a 4★ or 5★ character or weapon.")
    target = body.target_date.replace(tzinfo=None) if body.target_date else None
    entry = repo.add_wishlist(
        session,
        WishlistEntry(
            account_id=account.id,
            name=item.name,
            kind=item.kind,
            copies=min(body.copies, 7 if item.kind == "character" else 5),
            target_label=body.target_label,
            target_date=target,
        ),
    )
    return _entry_view(entry, catalog, server_now(account.region))


@router.delete("/accounts/{uid}/wishlist/{entry_id}", status_code=204)
def remove_from_wishlist(entry_id: int, account: AccountDep, session: SessionDep):
    if not repo.delete_wishlist(session, account.id, entry_id):
        raise HTTPException(404, "Not on your wishlist.")
