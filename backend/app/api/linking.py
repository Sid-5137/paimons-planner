"""Routes: link a HoYoverse account, sync through it, and read the character roster."""

from __future__ import annotations

import io
import json
import logging
import re
import time
import zipfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError

from app.api.deps import AccountDep, CatalogDep, ProfileDep, SessionDep
from app.gamedata.catalog import Catalog
from app.recommend.build import STAT_LABEL, check_build, map_talents, next_steps
from app.recommend.roles import ROLE_NAME, TAG_NAME
from app.services import linking
from app.services.helper_codes import CODE_TTL
from app.settings import REPO_DIR, request_mode
from app.sources import hoyolab
from app.sources.common import SourceError
from app.storage import repository as repo
from app.storage.db import get_engine
from app.storage.models import as_utc

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


def _error(exc: SourceError, status: int = 400) -> JSONResponse:
    return JSONResponse({"code": exc.code, "message": exc.message}, status_code=status)


class LoginRequest(BaseModel):
    account: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200, repr=False)
    flow_id: str | None = None
    captcha: dict[str, Any] | None = None
    email_code: str | None = Field(default=None, max_length=20)
    new_code: bool = False  # "Email me a new code" (still within the code limits)


@router.post("/link/login")
async def link_login(
    body: LoginRequest, request: Request, session: SessionDep, profile: ProfileDep
):
    box = request.app.state.secret_box
    try:
        linking.require_box(box)
        step = await hoyolab.login_step(
            request.app.state.login_flows,
            body.account.strip(),
            body.password,
            flow_id=body.flow_id,
            captcha=body.captcha,
            email_code=body.email_code,
            new_code=body.new_code,
            device_id=repo.login_device_id(session, profile, hoyolab.new_device_id),
        )
        log.info("Login step: %s", step.status)
        if step.status != "linked":
            return {
                "status": step.status,
                "flow_id": step.flow_id,
                "captcha": step.captcha,
                "note": step.note,
            }
        link = await linking.finish_link(
            get_engine(),
            box,
            profile.id,
            "password",
            step.cookies,
            can_sign_in=signs_in(request, profile.id),
        )
    except SourceError as exc:
        log.info("Login step failed: %s", exc.code)
        return _error(exc)
    return {"status": "linked", "link": link}


class CookieRequest(BaseModel):
    cookies: str = Field(min_length=10, max_length=20_000, repr=False)


@router.post("/link/cookies")
async def link_cookies(body: CookieRequest, request: Request, profile: ProfileDep):
    box = request.app.state.secret_box
    try:
        linking.require_box(box)
        cookies = hoyolab.parse_cookie_text(body.cookies)
        hoyolab.check_cookie_set(cookies)
        link = await linking.finish_link(
            get_engine(),
            box,
            profile.id,
            "cookies",
            cookies,
            can_sign_in=signs_in(request, profile.id),
        )
    except SourceError as exc:
        return _error(exc)
    return {"status": "linked", "link": link}


# --- Browser helper (extension/) ----------------------------------------------------------
#
# On a hosted site the helper can't know which private profile to link to, so the page asks
# for a one-time code (bound to the visitor's profile) and puts it in its address; the
# helper reads it from the open tab and sends it back with the cookies. The helper calls
# from its own origin, so /link/helper allows any origin. That's safe: it acts only on a
# valid one-time code. The helper sends text/plain so the browser skips the CORS preflight.

HELPER_CORS = {"Access-Control-Allow-Origin": "*"}
# What the helper needs at run time: the files a browser loads from the top of extension/
# (manifest, popup page, styles, script) plus the README, and every asset in these folders.
# tools/ (icon and packaging scripts) and store/ (store listing) stay out of the download.
# extension/tools/package.py picks the same files for the web-store zip.
EXTENSION_TOP_TYPES = frozenset({".json", ".html", ".css", ".js", ".md"})
EXTENSION_DIRS = ("icons", "_locales")
EXTENSION_DIR_TYPES = frozenset({".png", ".svg", ".json"})
_HELPER_ZIP: dict[str, bytes] = {}


def extension_files(folder: Path) -> list[str]:
    """The helper's runtime files, as sorted '/'-separated paths relative to extension/."""

    def wanted(path: Path, types: frozenset[str]) -> bool:
        return path.is_file() and not path.name.startswith(".") and path.suffix in types

    names = [p.name for p in folder.iterdir() if wanted(p, EXTENSION_TOP_TYPES)]
    for sub in EXTENSION_DIRS:
        if (folder / sub).is_dir():
            names += [
                p.relative_to(folder).as_posix()
                for p in (folder / sub).rglob("*")
                if wanted(p, EXTENSION_DIR_TYPES)
            ]
    return sorted(names)


class HelperRequest(BaseModel):
    code: str = Field(min_length=6, max_length=24)
    cookies: str = Field(min_length=10, max_length=20_000, repr=False)


@router.post("/link/helper-code")
def helper_code(request: Request, profile: ProfileDep):
    code = request.app.state.helper_codes.create(profile.id)
    return {"code": code, "expires_in": CODE_TTL}


@router.post("/link/helper")
async def link_with_helper(request: Request):
    def reply(body: dict[str, Any], status: int = 200) -> JSONResponse:
        return JSONResponse(body, status_code=status, headers=HELPER_CORS)

    try:
        body = HelperRequest.model_validate_json(await request.body())
    except ValidationError:
        return reply({"code": "bad_request", "message": "The helper sent something odd."}, 400)
    codes = request.app.state.helper_codes
    # Look first, use up later: if the login is refused (say HoYoLAB signed the user out), the
    # helper can try again with the same code instead of sending them back to the site.
    profile_id = codes.peek(body.code)
    if profile_id is None:
        return reply(
            {
                "code": "bad_code",
                "message": "That code has expired or was already used. On the planner's "
                "Account page, press Start linking again.",
            },
            400,
        )
    box = request.app.state.secret_box
    try:
        linking.require_box(box)
        cookies = hoyolab.parse_cookie_text(body.cookies)
        hoyolab.check_cookie_set(cookies)
        link = await linking.finish_link(
            get_engine(),
            box,
            profile_id,
            "helper",
            cookies,
            can_sign_in=signs_in(request, profile_id),
        )
    except SourceError as exc:
        return reply({"code": exc.code, "message": exc.message}, 400)
    codes.redeem(body.code)  # linked: the code is spent
    # A returning visitor: the new key is for the waiting page (GET /link/handoff), never for
    # the helper.
    key = link.pop("signed_in_key", None)
    if key:
        request.app.state.handoffs[profile_id] = (key, time.monotonic() + CODE_TTL)
    return reply({"status": "linked", "link": link})


@router.get("/link/handoff")
def link_handoff(request: Request, profile: ProfileDep):
    """The page waiting for the helper: a key if the helper signed it in to an earlier planner."""
    key, until = request.app.state.handoffs.pop(profile.id, (None, 0.0))
    return {"key": key if key and time.monotonic() < until else None}


def signs_in(request: Request, profile_id: str) -> bool:
    """Logging in on the public site can bring back an earlier planner; never the owner's."""
    mode = request_mode(request.scope, request.app.state.settings)
    return mode == "hosted" and profile_id != repo.LOCAL_PROFILE_ID


@router.get("/helper.zip")
def helper_zip():
    """The browser helper as a zip, for friends to install (until it's in the web stores)."""
    folder = REPO_DIR / "extension"
    if "zip" not in _HELPER_ZIP:
        if not (folder / "manifest.json").exists():
            raise HTTPException(404, "The browser helper isn't included in this installation.")
        buffer = io.BytesIO()
        # Inside a folder, so "Load unpacked" can point at the unzipped folder directly.
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            for name in extension_files(folder):
                z.write(folder / name, f"paimons-planner-helper/{name}")
        _HELPER_ZIP["zip"] = buffer.getvalue()
    return Response(
        _HELPER_ZIP["zip"],
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="paimons-planner-helper.zip"'},
    )


@router.get("/link")
def list_links(request: Request, session: SessionDep, profile: ProfileDep):
    box = request.app.state.secret_box
    out = []
    for link in repo.list_links(session, profile.id):
        try:
            cookies = box.open(link.cookies_encrypted) if box else None
        except ValueError:
            cookies = None
        out.append(linking.link_view(session, link, cookies))
    return {"secure_storage": box is not None, "links": out}


@router.post("/link/{link_id}/sync", status_code=202)
async def sync_link(
    link_id: int,
    background: BackgroundTasks,
    request: Request,
    session: SessionDep,
    profile: ProfileDep,
):
    box = request.app.state.secret_box
    if repo.get_link(session, profile.id, link_id) is None:
        raise HTTPException(404, "Link not found.")
    try:
        box = linking.require_box(box)
    except SourceError as exc:
        return _error(exc)
    if link_id in request.app.state.syncing:
        return _error(SourceError("busy", "A sync for this account is already running."), 409)
    run = repo.create_import_run(session, profile.id, "hoyolab")
    background.add_task(
        linking.run_link_sync,
        get_engine(),
        request.app.state.gacha_client,
        box,
        run.id,
        profile.id,
        link_id,
        request.app.state.syncing,
    )
    return {"id": run.id}


@router.delete("/link/{link_id}", status_code=204)
def unlink(link_id: int, session: SessionDep, profile: ProfileDep):
    link = repo.get_link(session, profile.id, link_id)
    if link is None:
        raise HTTPException(404, "Link not found.")
    repo.delete_link(session, link)


_GT_CACHE: dict[str, bytes] = {}


@router.get("/link/gt/{version}.js")
async def geetest_script(version: str, request: Request):
    """Serve Geetest's captcha script from our origin, as genshin.py's own login page does."""
    if version not in hoyolab.GT_SCRIPTS:
        raise HTTPException(404)
    if version not in _GT_CACHE:
        resp = await request.app.state.http.get(hoyolab.GT_SCRIPTS[version], timeout=15.0)
        if resp.status_code != 200:
            raise HTTPException(502, "Couldn't load the captcha.")
        _GT_CACHE[version] = resp.content
    return Response(_GT_CACHE[version], media_type="text/javascript")


# --- Characters ---------------------------------------------------------------------------

_PERCENT = re.compile(r"^\s*([\d.]+)\s*%\s*$")


def _num(value: str) -> float | None:
    m = _PERCENT.match(value or "")
    return float(m.group(1)) if m else None


def crit_value(artifact: dict[str, Any]) -> float:
    """CV = 2 × Crit Rate + Crit DMG, from substats only."""
    total = 0.0
    for sub in artifact.get("sub_stats", []):
        value = _num(sub["value"])
        if value is None:
            continue
        if sub["name"] == "CRIT Rate":
            total += 2 * value
        elif sub["name"] == "CRIT DMG":
            total += value
    return round(total, 1)


def role_view(info) -> dict[str, Any]:
    """Main DPS, Sub-DPS or Support, the tags and why (app/recommend/roles.py)."""
    return {
        "role": info.role,
        "name": info.name,
        "tags": [{"key": t, "name": TAG_NAME.get(t, t)} for t in info.tags],
        "also": [{"key": r, "name": ROLE_NAME[r]} for r in info.also],
        "reasons": list(info.reasons),
        "ours": info.source == "ours",
    }


def build_view(check, profile) -> dict[str, Any]:
    return {
        "status": check.status,
        "score": check.score,
        "grade": check.grade,
        "findings": [
            {"severity": f.severity, "area": f.area, "message": f.message} for f in check.findings
        ],
        "good": check.good,
        "profile": {
            "role": profile.role,
            "scaling": profile.scaling,
            "sands": [STAT_LABEL.get(x, x) for x in profile.sands],
            "goblet": [STAT_LABEL.get(x, x) for x in profile.goblet],
            "circlet": [STAT_LABEL.get(x, x) for x in profile.circlet],
            "energy_recharge": profile.energy_recharge,
            "sets": list(profile.sets),
            "source": profile.source,
            "confidence": profile.confidence,
        },
    }


def character_view(c: dict[str, Any], catalog: Catalog) -> dict[str, Any]:
    icon, side_icon = catalog.character_icons(c["name"], c.get("id"))
    weapon_item = catalog.items.get(c["weapon"]["name"])
    sets: dict[str, int] = {}
    for a in c["artifacts"]:
        sets[a["set"]] = sets.get(a["set"], 0) + 1
    active_sets = [
        {"name": name, "pieces": 4 if n >= 4 else 2}
        for name, n in sorted(sets.items(), key=lambda kv: -kv[1])
        if n >= 2
    ]
    artifacts = [
        {**a, "crit_value": crit_value(a)} for a in sorted(c["artifacts"], key=lambda a: a["slot"])
    ]
    return {
        **c,
        "icon": icon,
        "side_icon": side_icon,
        "weapon": {**c["weapon"], "icon": weapon_item.icon if weapon_item else None},
        "artifacts": artifacts,
        "active_sets": active_sets,
        "total_crit_value": round(sum(a["crit_value"] for a in artifacts), 1),
    }


@router.get("/accounts/{uid}/characters")
def characters(account: AccountDep, session: SessionDep, catalog: CatalogDep):
    snapshot = repo.current_roster(session, account.id)
    if snapshot is None:
        raise HTTPException(404, "No characters synced yet. Link your HoYoverse account first.")
    roster = json.loads(snapshot.data)
    roster.sort(key=lambda c: (-c["rarity"], -c["level"], -c["constellation"], c["name"]))
    checked = []
    views = []
    for c in roster:
        profile = catalog.profile_for(c["name"], c["element"])
        item = catalog.items.get(c["name"])
        names = (item.kit or {}).get("talent_names") if item else None
        check = check_build(c, profile, adventure_rank=account.adventure_rank, talent_names=names)
        checked.append((c, check))
        views.append(
            {
                **character_view(c, catalog),
                "talent_levels": map_talents(c, names),
                "build": build_view(check, profile),
                "role": role_view(catalog.role_for(c["name"], c["element"])),
            }
        )
    fetched = snapshot.fetched_at
    return {
        "source": snapshot.source,
        "fetched_at": fetched.isoformat().replace("+00:00", "Z") + ("" if fetched.tzinfo else "Z"),
        "adventure_rank": account.adventure_rank,
        "next_steps": next_steps(checked),
        "characters": views,
    }


# --- Live status --------------------------------------------------------------------------

STATUS_MAX_AGE_SECONDS = 10 * 60


@router.get("/accounts/{uid}/status")
async def account_status(
    account: AccountDep, session: SessionDep, request: Request, refresh: bool = True
):
    """Resin, commissions and this month's primogem income. Refreshed when older than 10 min."""
    from datetime import UTC, datetime

    row = repo.get_status(session, account.id)
    fetched = as_utc(row.fetched_at) if row else None
    stale = (
        fetched is None or (datetime.now(UTC) - fetched).total_seconds() > STATUS_MAX_AGE_SECONDS
    )
    box = request.app.state.secret_box
    if refresh and stale and account.link_id and box is not None:
        await linking.refresh_status(get_engine(), box, account.profile_id, account.uid)
        session.expire_all()
        row = repo.get_status(session, account.id)
    if row is None:
        return {"available": False, "linked": account.link_id is not None}
    return {"available": True, "linked": account.link_id is not None, **json.loads(row.data)}
