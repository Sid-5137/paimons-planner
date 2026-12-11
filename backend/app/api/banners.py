"""Routes: current and upcoming banners, projected version dates, and the wishlist."""

from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import AccountDep, CatalogDep, SessionDep
from app.api.views import banner_view, server_now
from app.gamedata.regions import utc_offset
from app.pity.config import Track
from app.pity.engine import history_looks_complete
from app.pity.schedule import project_versions
from app.services import linking
from app.services.balance import compute_balance
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import HoyolabLink, WishlistEntry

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


# A character that isn't in the game yet (no leak sources: the player types the name).
FUTURE_NAME = re.compile(r"[A-Za-z][A-Za-z .'-]{1,39}")


class WishlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    future: bool = False  # a character that isn't out yet, typed by the player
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
        "released": item is not None,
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
    name = " ".join(body.name.split())
    item = catalog.items.get(name) or next(
        (i for i in catalog.items.values() if i.name.casefold() == name.casefold()), None
    )
    if item is not None:
        if item.kind not in ("character", "weapon") or item.rarity < 4:
            raise HTTPException(400, "Pick a 4★ or 5★ character or weapon.")
        name, kind = item.name, item.kind
    elif body.future and FUTURE_NAME.fullmatch(name):
        kind = "character"  # odds as for any featured 5★; icons appear once they're out
    else:
        raise HTTPException(400, "Pick a 4★ or 5★ character or weapon.")
    target = body.target_date.replace(tzinfo=None) if body.target_date else None
    entry = repo.add_wishlist(
        session,
        WishlistEntry(
            account_id=account.id,
            name=name,
            kind=kind,
            copies=min(body.copies, 7 if kind == "character" else 5),
            target_label=body.target_label,
            target_date=target,
        ),
    )
    return _entry_view(entry, catalog, server_now(account.region))


@router.delete("/accounts/{uid}/wishlist/{entry_id}", status_code=204)
def remove_from_wishlist(entry_id: int, account: AccountDep, session: SessionDep):
    if not repo.delete_wishlist(session, account.id, entry_id):
        raise HTTPException(404, "Not on your wishlist.")


# --- Balances (primogems, Genesis Crystals) -----------------------------------------------

_LOG_REFRESHED: dict[int, float] = {}
LOG_MAX_AGE_SECONDS = 10 * 60


def _balance_view(bal) -> dict:
    return {
        "value": bal.value,
        "source": bal.source,
        "as_of": bal.as_of.isoformat().replace("+00:00", "Z") if bal.as_of else None,
        "entries": bal.entries,
        "needs_anchor": bal.needs_anchor,
        "note": bal.note,
        "log_total": bal.log_total,
    }


@router.get("/accounts/{uid}/balance")
async def balance(
    account: AccountDep,
    session: SessionDep,
    request: Request,
    refresh: bool = True,
):
    """Current primogems and Genesis Crystals, worked out from the transaction log."""
    import time as _time

    box = request.app.state.secret_box
    fresh = _time.monotonic() - _LOG_REFRESHED.get(account.id, -1e9) < LOG_MAX_AGE_SECONDS
    if refresh and not fresh and account.link_id and box is not None:
        link = session.get(HoyolabLink, account.link_id)
        if link is not None:
            try:
                cookies = box.open(link.cookies_encrypted)
                # (Set first: if it's slow, the next sync reads it, not every visit.)
                _LOG_REFRESHED[account.id] = _time.monotonic()
                async with asyncio.timeout(linking.ON_DEMAND_SECONDS):
                    await linking.sync_currency_logs(
                        get_engine(), account.profile_id, account.uid, cookies
                    )
            except (ValueError, TimeoutError):  # unreadable login, or HoYoLAB is slow
                pass
        session.expire_all()

    wishes = repo.load_wishes(session, account.id)
    full = history_looks_complete(wishes)  # what the dashboard calls "full history detected"
    first_wish = min((w.time for w in wishes), default=None)
    first_wish_utc = (
        first_wish - timedelta(hours=utc_offset(account.region)) if first_wish else None
    )
    # Every account has primogem entries, so some mean the logs have been read.
    log_read = bool(repo.currency_changes(session, account.id, "primogem"))
    out = {"linked": account.link_id is not None}
    for kind, key in (("primogem", "primogems"), ("crystal", "crystals")):
        entries = repo.currency_changes(session, account.id, kind)
        anchor = repo.get_anchor(session, account.id, kind)
        bal = compute_balance(
            entries,
            (anchor.balance, anchor.at) if anchor else None,
            first_wish_utc,
            full_history=full,
            log_read=log_read,
        )
        out[key] = _balance_view(bal)
    return out


class BalanceIn(BaseModel):
    primogems: int | None = Field(default=None, ge=0, le=10_000_000)
    crystals: int | None = Field(default=None, ge=0, le=10_000_000)


@router.put("/accounts/{uid}/balance")
def set_balance(body: BalanceIn, account: AccountDep, session: SessionDep):
    """Remember what the player says they have now; later log entries adjust it."""
    if body.primogems is not None:
        repo.set_anchor(session, account.id, "primogem", body.primogems)
    if body.crystals is not None:
        repo.set_anchor(session, account.id, "crystal", body.crystals)
    return {"ok": True}


@router.delete("/accounts/{uid}/balance/{kind}", status_code=204)
def clear_balance(kind: str, account: AccountDep, session: SessionDep):
    """Forget a typed balance so the log's own total is used again."""
    if kind not in ("primogem", "crystal"):
        raise HTTPException(404)
    repo.clear_anchor(session, account.id, kind)
