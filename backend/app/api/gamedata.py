"""Routes: which game data is loaded, and a manual "check for updates" (local mode)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import CatalogDep, ModeDep
from app.services.gamedata import refresh

router = APIRouter(prefix="/api")


@router.get("/gamedata")
def gamedata_info(catalog: CatalogDep, request: Request):
    lock = request.app.state.__dict__.get("gamedata_lock")
    return {
        "date": catalog.data_date,
        "refreshed": catalog.data_refreshed,
        "checking": bool(lock and lock.locked()),
        "auto_hours": request.app.state.settings.gamedata_refresh_hours,
    }


@router.post("/gamedata/refresh")
async def gamedata_refresh(request: Request, mode: ModeDep):
    cfg = request.app.state.settings
    if mode != "local":
        raise HTTPException(403, "Game data refreshes on its own on the hosted site.")
    return await refresh(request.app, cfg)
