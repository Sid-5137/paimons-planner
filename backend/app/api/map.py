"""Routes: the Map page. HoYoLAB's map and spots for everyone; ticked-off spots and the
Battle Chronicle's exploration for an account."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.deps import AccountDep, SessionDep
from app.services import linking
from app.services.map_data import MapStore, all_found, explored_areas
from app.sources.common import SourceError
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import as_utc

router = APIRouter(prefix="/api")

SOURCE = "https://act.hoyolab.com/ys/app/interactive-map/index.html"
PROGRESS_MAX_AGE_SECONDS = 6 * 3600  # exploration moves slowly; syncs refresh it too
MAX_MARKS_PER_CALL = 2000


def get_store(request: Request) -> MapStore:
    return request.app.state.map_store


StoreDep = Annotated[MapStore, Depends(get_store)]


def _error(exc: SourceError) -> JSONResponse:
    return JSONResponse({"code": exc.code, "message": exc.message}, status_code=503)


async def _known_map(store: MapStore, map_id: int) -> None:
    if map_id not in {m["id"] for m in await store.maps()}:
        raise HTTPException(404, "No such map.")


@router.get("/map")
async def maps(store: StoreDep):
    """The maps (with tile layouts) and the page's quick layers."""
    try:
        items = await store.maps()
    except SourceError as exc:
        return _error(exc)
    return {"maps": items, "layers": list(store.config.layers), "source": SOURCE}


@router.get("/map/{map_id}")
async def map_spots(map_id: int, store: StoreDep, request: Request):
    """Every spot on one map, by category (the same for everyone, so browsers may keep it)."""
    try:
        await _known_map(store, map_id)
        body, tag = await store.encoded(map_id)
    except SourceError as exc:
        return _error(exc)
    headers = {"Cache-Control": "public, max-age=3600", "ETag": tag}
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.get("/map/{map_id}/spots/{point_id}")
async def spot_note(map_id: int, point_id: int, store: StoreDep):
    """A spot's note and screenshot from HoYoLAB, fetched when someone opens it."""
    try:
        await _known_map(store, map_id)
        return await store.note(map_id, point_id)
    except KeyError:
        raise HTTPException(404, "No such spot.") from None
    except SourceError as exc:
        return _error(exc)


def progress_view(data: dict[str, Any] | None, stats_by_label: dict[int, str]) -> dict | None:
    """The saved exploration, with each counter put next to its map category."""
    if not data or "error" in data:
        return None
    stats = data.get("stats") or {}
    return {
        "fetched_at": data.get("fetched_at"),
        "have": {str(label): stats[key] for label, key in stats_by_label.items() if key in stats},
        "regions": data.get("regions") or [],
    }


@router.get("/accounts/{uid}/map")
async def account_map(account: AccountDep, session: SessionDep, request: Request, store: StoreDep):
    """Ticked-off spots, and exploration from the Battle Chronicle (refreshed when old)."""
    row = repo.get_progress(session, account.id)
    fetched = as_utc(row.fetched_at) if row else None
    stale = (
        fetched is None or (datetime.now(UTC) - fetched).total_seconds() > PROGRESS_MAX_AGE_SECONDS
    )
    box = request.app.state.secret_box
    if stale and account.link_id and box is not None:
        await linking.refresh_progress(get_engine(), box, account.profile_id, account.uid)
        session.expire_all()
        row = repo.get_progress(session, account.id)
    data = json.loads(row.data) if row else None
    progress = progress_view(data, store.config.stats())
    return {
        "linked": account.link_id is not None,
        "done": {str(k): v for k, v in repo.map_marks(session, account.id).items()},
        "progress": progress,
        "progress_error": (data or {}).get("error"),
        "left": await _left(store, data if progress else None),
    }


async def _left(store: MapStore, data: dict[str, Any] | None) -> dict[str, Any]:
    """What the Battle Chronicle proves is done, for "Only what's left": fully explored areas
    (on one map) and kinds with every spot found."""
    config = store.config
    if not data:
        return {"map": config.explored_map, "areas": [], "names": [], "all_found": []}
    try:
        totals = await store.totals()
    except SourceError:
        totals = {}
    areas = explored_areas(data.get("regions") or [], config.explored_areas)
    return {
        "map": config.explored_map,
        "areas": areas,
        "names": [config.explored_areas[a][0] for a in areas],  # e.g. "Mondstadt"
        "all_found": all_found(
            data.get("stats") or {}, config.stats(), totals, config.labels_where("all_found")
        ),
    }


class MarkRequest(BaseModel):
    map_id: int
    point_ids: list[int] = Field(max_length=MAX_MARKS_PER_CALL)
    done: bool = True


@router.put("/accounts/{uid}/map/done")
def mark_spots(body: MarkRequest, account: AccountDep, session: SessionDep):
    """Tick spots off (or untick them) for this account."""
    repo.set_map_marks(session, account.id, body.map_id, body.point_ids, body.done)
    return {"done": {str(k): v for k, v in repo.map_marks(session, account.id).items()}}
