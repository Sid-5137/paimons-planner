from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from app.api import views
from app.api.deps import AccountDep, CatalogDep, ModeDep, ProfileDep, SessionDep, SettingsDep
from app.pity.config import DEFAULT_RULES, Track
from app.pity.engine import Tri
from app.pity.planner import (
    Budget,
    CharacterStart,
    Curve,
    TargetedStart,
    character_curve,
    character_worst_case,
    sequential,
    targeted_curve,
    targeted_worst_case,
)
from app.services.imports import import_uigf_file, run_api_import
from app.settings import REPO_DIR
from app.sources.common import SourceError
from app.sources.gacha_log import parse_wish_url
from app.sources.uigf import export_uigf
from app.storage import repository as repo
from app.storage.db import get_engine

router = APIRouter(prefix="/api")
APP_VERSION = "0.1.0"


# --- Meta -------------------------------------------------------------------------------


@router.get("/meta")
def meta(catalog: CatalogDep, cfg: SettingsDep, mode: ModeDep, session: SessionDep):
    latest = max((b.version for b in catalog.banners), default=None, key=_version_key)
    owner = mode == "local"
    return {
        "mode": mode,
        "app_version": APP_VERSION,
        "game_version": latest,
        "items": len(catalog.items),
        "banners": len(catalog.banners),
        # The owner only: where the browser helper lives, the friends' site address while
        # host.cmd runs, and whether their own data can be opened there (phone link).
        "extension_dir": str(REPO_DIR / "extension") if owner else None,
        "public_url": public_url(cfg) if owner else None,
        "phone_link": bool(repo.ensure_local_profile(session).key_hash) if owner else None,
    }


PUBLIC_URL = re.compile(r"^https://[a-z0-9.-]+$")


def public_url(cfg) -> str | None:
    """The friends' site address: PP_PUBLIC_URL on a server, or the file host.cmd writes next
    to the database while it runs on the PC."""
    if cfg.public_url:
        return cfg.public_url if PUBLIC_URL.match(cfg.public_url) else None
    try:
        url = (cfg.db_path.parent / "public-url.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return url if PUBLIC_URL.match(url) else None


def _version_key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", v))


@router.post("/profile")
def create_profile(session: SessionDep, mode: ModeDep):
    """Hosted mode: create a profile and return its private key (shown once)."""
    if mode == "local":
        return {"mode": "local", "key": None}
    _, key = repo.create_keyed_profile(session)
    return {"mode": mode, "key": key}


USERNAME = re.compile(r"^[\w .'-]{2,24}$")
DELETE_AFTER = timedelta(days=7)


def profile_view(mode: str, profile) -> dict:
    return {
        "mode": mode,
        "username": profile.username,
        "is_admin": bool(profile.is_admin),
        "delete_after": _utc(profile.delete_after),
    }


@router.get("/profile")
def get_profile_info(profile: ProfileDep, mode: ModeDep):
    return profile_view(mode, profile)


class ProfileUpdate(BaseModel):
    username: str = Field(min_length=1, max_length=40)


@router.put("/profile")
def update_profile(body: ProfileUpdate, session: SessionDep, profile: ProfileDep, mode: ModeDep):
    name = " ".join(body.username.split())
    if not USERNAME.match(name):
        raise HTTPException(
            422, "Use 2 to 24 letters, numbers, spaces, dots, dashes or underscores."
        )
    profile.username = name
    session.add(profile)
    session.commit()
    return profile_view(mode, profile)


@router.post("/profile/deletion")
def schedule_deletion(session: SessionDep, profile: ProfileDep, mode: ModeDep):
    """ "Delete my account": everything goes in 7 days unless cancelled. Syncing pauses now."""
    if profile.delete_after is None:
        repo.schedule_deletion(session, profile, datetime.now(UTC) + DELETE_AFTER)
    return profile_view(mode, profile)


@router.delete("/profile/deletion")
def cancel_deletion(session: SessionDep, profile: ProfileDep, mode: ModeDep):
    repo.schedule_deletion(session, profile, None)
    return profile_view(mode, profile)


def _utc(t: datetime | None) -> str | None:
    if t is None:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).isoformat()


@router.post("/profile/phone-link")
def make_phone_link(session: SessionDep, mode: ModeDep):
    """The owner: a private key that opens their own data on the friends' site (a phone).

    Making a new one turns the previous one off. Shown once; only its hash is stored.
    """
    if mode != "local":
        raise HTTPException(403, "Only on the planner's own computer.")
    return {"key": repo.set_local_profile_key(session)}


@router.delete("/profile/phone-link", status_code=204)
def remove_phone_link(session: SessionDep, mode: ModeDep):
    if mode != "local":
        raise HTTPException(403, "Only on the planner's own computer.")
    repo.clear_local_profile_key(session)


# --- Imports ----------------------------------------------------------------------------


class ImportRequest(BaseModel):
    url: str = Field(min_length=10, max_length=8000, repr=False)


@router.post("/imports", status_code=202)
async def start_import(
    body: ImportRequest,
    background: BackgroundTasks,
    request: Request,
    session: SessionDep,
    profile: ProfileDep,
):
    try:
        url = parse_wish_url(body.url)
    except SourceError as exc:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=400)
    run = repo.create_import_run(session, profile.id, "api")
    background.add_task(
        run_api_import, get_engine(), request.app.state.gacha_client, run.id, profile.id, url
    )
    return {"id": run.id}


@router.get("/imports/{run_id}")
def import_status(run_id: str, session: SessionDep, profile: ProfileDep):
    run = repo.get_import_run(session, profile.id, run_id)
    if run is None:
        raise HTTPException(404, "Import not found.")
    uid = None
    if run.account_id is not None:
        from app.storage.models import Account

        account = session.get(Account, run.account_id)
        uid = account.uid if account else None
    return {
        "id": run.id,
        "status": run.status,
        "stage": run.stage,
        "pages": run.pages,
        "fetched": run.fetched,
        "added": run.added,
        "uid": uid,
        # A finished sync can still carry a note (e.g. characters hidden on HoYoLAB).
        "error": {"code": run.error_code, "message": run.error_message} if run.error_code else None,
    }


@router.post("/imports/uigf")
async def import_uigf(
    file: UploadFile, session: SessionDep, profile: ProfileDep, catalog: CatalogDep
):
    raw = await file.read()
    try:
        results = import_uigf_file(session, profile.id, raw, catalog)
    except SourceError as exc:
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=400)
    return {"accounts": results}


# --- Accounts ---------------------------------------------------------------------------


@router.get("/accounts")
def list_accounts(session: SessionDep, profile: ProfileDep):
    return [views.account_summary(session, a) for a in repo.list_accounts(session, profile.id)]


@router.get("/accounts/{uid}/overview")
def account_overview(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    return views.overview(session, account, catalog)


@router.get("/accounts/{uid}/wishes")
def account_wishes(
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
    track: Track | None = None,
    min_rank: int = 3,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
):
    _, _, states, _ = views.compute(session, account, catalog)
    rows = [
        r
        for t, st in states.items()
        if track is None or t is track
        for r in st.rows
        if r.wish.rank >= min_rank and (not q or q.lower() in r.wish.name.lower())
    ]
    rows.sort(key=lambda r: int(r.wish.id), reverse=True)
    limit = max(1, min(limit, 500))
    return {
        "total": len(rows),
        "items": [views.row_view(r, catalog) for r in rows[offset : offset + limit]],
    }


class TargetRequest(BaseModel):
    banner_id: str
    target: str | None


@router.put("/accounts/{uid}/targets")
def set_target(body: TargetRequest, account: AccountDep, session: SessionDep, catalog: CatalogDep):
    banner = next((b for b in catalog.banners if b.id == body.banner_id), None)
    if banner is None:
        raise HTTPException(404, "Unknown banner.")
    if body.target is not None and body.target not in banner.featured5:
        raise HTTPException(400, "That item isn't a 5★ on this banner.")
    repo.set_target(session, account.id, body.banner_id, body.target)
    return views.overview(session, account, catalog)


class TrackSettingRequest(BaseModel):
    history_complete: bool = False
    guarantee: Literal["yes", "no"] | None = None
    radiance: int | None = Field(default=None, ge=0, le=3)


@router.put("/accounts/{uid}/tracks/{track}")
def set_track_setting(
    track: Track,
    body: TrackSettingRequest,
    account: AccountDep,
    session: SessionDep,
    catalog: CatalogDep,
):
    repo.set_track_override(
        session,
        account.id,
        track,
        body.history_complete,
        Tri(body.guarantee) if body.guarantee else None,
        body.radiance,
    )
    return views.overview(session, account, catalog)


@router.get("/accounts/{uid}/export")
def export_account(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    doc = export_uigf(
        [(account.uid, account.region, repo.load_records(session, account.id))],
        catalog,
        APP_VERSION,
    )
    return JSONResponse(
        doc,
        headers={
            "Content-Disposition": f'attachment; filename="uigf_{account.uid}.json"',
        },
    )


@router.delete("/accounts/{uid}", status_code=204)
def delete_account(account: AccountDep, session: SessionDep):
    repo.delete_account(session, account)


# --- Planner ----------------------------------------------------------------------------


class CharacterStartIn(BaseModel):
    pity: int = Field(default=0, ge=0, le=89)
    guaranteed: bool = False
    radiance: int = Field(default=0, ge=0, le=3)


class TargetedStartIn(BaseModel):
    pity: int = Field(default=0, ge=0, le=89)
    guaranteed: bool = False
    fate_points: int = Field(default=0, ge=0, le=1)


class BudgetIn(BaseModel):
    primogems: int = Field(default=0, ge=0, le=10_000_000)
    fates: int = Field(default=0, ge=0, le=100_000)
    starglitter: int = Field(default=0, ge=0, le=100_000)
    daily_primogems: int = Field(default=0, ge=0, le=10_000)
    days: int = Field(default=0, ge=0, le=365)
    extra_primogems: int = Field(default=0, ge=0, le=1_000_000)


class PlanRequest(BaseModel):
    goal: Literal["character", "weapon", "chronicled", "character_then_weapon"]
    copies: int = Field(default=1, ge=1, le=7)
    weapon_copies: int = Field(default=1, ge=1, le=5)
    character_start: CharacterStartIn = CharacterStartIn()
    weapon_start: TargetedStartIn = TargetedStartIn()
    chronicled_start: TargetedStartIn = TargetedStartIn()
    budget: BudgetIn = BudgetIn()


@router.post("/planner")
def plan(body: PlanRequest):
    weapon_pity_max = DEFAULT_RULES.tracks[Track.WEAPON].five.hard - 1
    ws = body.weapon_start
    weapon = TargetedStart(min(ws.pity, weapon_pity_max), ws.guaranteed, ws.fate_points)
    cs = body.character_start
    char = CharacterStart(cs.pity, cs.guaranteed, cs.radiance)
    chron = TargetedStart(body.chronicled_start.pity, False, body.chronicled_start.fate_points)

    curve: Curve
    if body.goal == "character":
        curve = character_curve(body.copies, char)
        worst = character_worst_case(body.copies, char)
    elif body.goal == "weapon":
        curve = targeted_curve(Track.WEAPON, body.weapon_copies, weapon)
        worst = targeted_worst_case(Track.WEAPON, body.weapon_copies, weapon)
    elif body.goal == "chronicled":
        curve = targeted_curve(Track.CHRONICLED, body.copies, chron)
        worst = targeted_worst_case(Track.CHRONICLED, body.copies, chron)
    else:
        curve = sequential(
            character_curve(body.copies, char),
            targeted_curve(Track.WEAPON, body.weapon_copies, weapon),
        )
        worst = character_worst_case(body.copies, char) + targeted_worst_case(
            Track.WEAPON, body.weapon_copies, weapon
        )

    b = body.budget
    pulls = Budget(
        b.primogems, b.fates, b.starglitter, b.daily_primogems, b.days, b.extra_primogems
    ).pulls()
    horizon = len(curve.cdf) - 1
    shown = max(min(horizon, curve.pulls_for(0.995)), min(pulls, horizon))
    step = max(1, shown // 120)
    points = [{"pulls": n, "p": round(curve.within(n), 5)} for n in range(0, shown + 1, step)]
    if points[-1]["pulls"] != shown:
        points.append({"pulls": shown, "p": round(curve.within(shown), 5)})
    return {
        "available_pulls": pulls,
        "probability": curve.within(pulls),
        "expected_pulls": curve.expected,
        "worst_case_pulls": worst,
        "pulls_for": {str(q): curve.pulls_for(q / 100) for q in (25, 50, 75, 90, 99)},
        "curve": points,
    }


# --- Feedback ---------------------------------------------------------------------------


class FeedbackIn(BaseModel):
    message: str = Field(min_length=3, max_length=2000)
    page: str = Field(default="", max_length=200)
    contact: str = Field(default="", max_length=200)


@router.post("/feedback", status_code=204)
def send_feedback(body: FeedbackIn, session: SessionDep, profile: ProfileDep):
    """ "Report a problem": stored for the site owner (scripts/feedback.py)."""
    repo.add_feedback(session, profile.id, body.page, body.message.strip(), body.contact.strip())


# --- Icons ------------------------------------------------------------------------------

_ICON_RE = re.compile(r"^UI_[A-Za-z0-9_]{1,80}$")
_ICON_SOURCES = ("https://enka.network/ui/{}.png", "https://gi.yatta.moe/assets/UI/{}.png")


@router.get("/icons/{name}.png")
async def icon(name: str, request: Request, cfg: SettingsDep, catalog: CatalogDep):
    """Serve game icons from a local disk cache, fetching each one at most once (and only
    icons the game data knows, so the cache can't be filled with arbitrary downloads)."""
    if not _ICON_RE.match(name):
        raise HTTPException(404)
    cache_dir = cfg.db_path.parent / "icons"
    path = cache_dir / f"{name}.png"
    if not path.exists() and name not in catalog.icon_names:
        raise HTTPException(404)
    if not path.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        http = request.app.state.http
        for template in _ICON_SOURCES:
            try:
                resp = await http.get(template.format(name), timeout=15.0)
            except Exception:  # noqa: BLE001
                continue
            if resp.status_code == 200 and resp.headers.get("content-type", "").startswith(
                "image/"
            ):
                path.write_bytes(resp.content)
                break
        else:
            raise HTTPException(404)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "max-age=604800"})
