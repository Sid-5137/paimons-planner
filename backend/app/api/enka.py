"""Route: look up a player's in-game showcase by UID (Enka.Network), no login needed."""

from __future__ import annotations

import json
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.api.deps import CatalogDep, ProfileDep, SessionDep
from app.gamedata.regions import region_for_uid
from app.sources.common import SourceError
from app.sources.enka import fetch_showcase
from app.storage import repository as repo
from app.storage.models import as_utc, utcnow

router = APIRouter(prefix="/api")

MIN_INTERVAL = timedelta(minutes=2)  # Enka refreshes a showcase at most this often anyway


@router.post("/enka/{uid}")
async def lookup_showcase(
    uid: str, request: Request, session: SessionDep, profile: ProfileDep, catalog: CatalogDep
):
    if not uid.isdigit() or not 9 <= len(uid) <= 10:
        raise HTTPException(400, "A UID is 9 or 10 digits.")
    account = repo.get_account(session, profile.id, uid)
    cached = repo.get_roster(session, account.id, "enka") if account else None
    if account is not None and cached is not None:
        fetched = as_utc(cached.fetched_at)
        if utcnow() - fetched < MIN_INTERVAL:
            return {
                "uid": uid,
                "nickname": account.nickname,
                "adventure_rank": account.adventure_rank,
                "characters": len(json.loads(cached.data)),
                "hidden": False,
                "cached": True,
            }
    try:
        showcase = await fetch_showcase(request.app.state.http, uid, catalog)
    except SourceError as exc:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=400)
    # Only now: a mistyped UID mustn't leave an account behind.
    account = repo.get_or_create_account(session, profile.id, uid, region_for_uid(uid))
    if showcase.nickname:
        account.nickname = showcase.nickname
    if showcase.adventure_rank:
        account.adventure_rank = showcase.adventure_rank
    session.add(account)
    session.commit()
    if showcase.characters:
        repo.save_roster(session, account.id, "enka", json.dumps(showcase.characters))
    return {
        "uid": uid,
        "nickname": showcase.nickname,
        "adventure_rank": showcase.adventure_rank,
        "abyss": showcase.abyss,
        "characters": len(showcase.characters),
        "hidden": showcase.hidden,
        "cached": False,
    }
