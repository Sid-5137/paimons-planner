from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app.api.admin import router as admin_router
from app.api.artifacts import router as artifacts_router
from app.api.banners import router as banners_router
from app.api.endgame import router as endgame_router
from app.api.enka import router as enka_router
from app.api.farming import router as farming_router
from app.api.gamedata import router as gamedata_router
from app.api.linking import router as linking_router
from app.api.map import router as map_router
from app.api.pulls import router as pulls_router
from app.api.routes import router
from app.api.team_two import router as team_two_router
from app.api.teams import router as teams_router
from app.hosting import HELPER_PATH
from app.hosting import install as install_protection
from app.secret_box import SecretBox, load_secret_box
from app.security import install_log_redaction
from app.services.admin_access import AdminSessions
from app.services.cleanup import cleanup_loop
from app.services.gamedata import gamedata_refresh_loop, news_loop, reload_catalog
from app.services.helper_codes import HelperCodes
from app.services.login_guard import DbLoginGuard
from app.services.map_data import MapStore, load_config
from app.services.news import NewsStore
from app.services.scheduler import auto_sync_loop
from app.settings import Settings, settings
from app.sources.gacha_log import GachaLogClient, Throttle
from app.sources.hoyolab import LoginFlows
from app.storage.db import get_engine, init_engine
from app.storage.repository import close_interrupted_runs

USER_AGENT = "PaimonsPlanner/0.1 (personal wish tracker)"


def create_app(
    cfg: Settings = settings,
    http: httpx.AsyncClient | None = None,
    secret_box: SecretBox | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        install_log_redaction()
        init_engine(cfg.db_path)
        with Session(get_engine()) as s:
            close_interrupted_runs(s)
        app.state.settings = cfg
        client = http or httpx.AsyncClient(headers={"User-Agent": USER_AGENT})
        app.state.http = client
        app.state.gacha_client = GachaLogClient(client, Throttle(cfg.hoyo_min_interval))
        app.state.map_store = MapStore(
            client, cfg.db_path.parent / "map", load_config(cfg.data_dir)
        )
        app.state.news_store = NewsStore(client, cfg.db_path.parent / "news.json")
        reload_catalog(app, cfg)
        app.state.secret_box = secret_box if secret_box is not None else load_secret_box()
        # Email-code limits outlive restarts (a forgotten limit means asking HoYoverse again).
        app.state.login_flows = LoginFlows(
            guard=DbLoginGuard(cfg.db_path.parent / "login-guard.key")
        )
        app.state.helper_codes = HelperCodes()
        app.state.admin_sessions = AdminSessions()
        app.state.handoffs = {}  # profile id → (key, expires): the helper signed a page in
        app.state.syncing = set()
        tasks = [asyncio.create_task(cleanup_loop())]
        if cfg.auto_sync_hours > 0:
            tasks.append(asyncio.create_task(auto_sync_loop(app, cfg.auto_sync_hours)))
        if cfg.gamedata_refresh_hours > 0:  # off in tests: no background fetching
            tasks.append(asyncio.create_task(gamedata_refresh_loop(app, cfg)))
            tasks.append(asyncio.create_task(news_loop(app)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            if http is None:
                await client.aclose()

    local = cfg.mode == "local"
    app = FastAPI(
        title="Paimon's Planner",
        lifespan=lifespan,
        docs_url="/api/docs" if local else None,  # no API explorer on the public site
        openapi_url="/openapi.json" if local else None,
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    install_protection(app, cfg)
    # JSON and the site's scripts shrink ~4x; it matters on phones over the tunnel.
    app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        # The traceback is still logged (redacted). Visitors get a plain message, not "500".
        # (This runs outside the other middleware, so the helper's CORS header is added here.)
        helper = request.url.path == HELPER_PATH
        return JSONResponse(
            {
                "code": "server_error",
                "message": "Something went wrong on our side. Please try again; if it keeps "
                "happening, tell us with “Report a problem” at the bottom of the page.",
            },
            status_code=500,
            headers={"Access-Control-Allow-Origin": "*"} if helper else None,
        )

    app.include_router(router)
    app.include_router(linking_router)
    app.include_router(teams_router)
    app.include_router(team_two_router)
    app.include_router(banners_router)
    app.include_router(pulls_router)
    app.include_router(endgame_router)
    app.include_router(farming_router)
    app.include_router(artifacts_router)
    app.include_router(gamedata_router)
    app.include_router(enka_router)
    app.include_router(map_router)
    app.include_router(admin_router)
    _mount_frontend(app, cfg.frontend_dir)
    return app


class BuildAssets(StaticFiles):
    """The site's built files. Names under immutable/ change whenever their content does, so
    browsers may keep them for a year instead of asking again on every visit."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        immutable = path.replace("\\", "/").startswith("immutable/")  # Windows paths
        if immutable and response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def _mount_frontend(app: FastAPI, build_dir: Path) -> None:
    """Serve the built SvelteKit SPA in production; unknown paths fall back to index.html."""
    index = build_dir / "index.html"
    if not index.exists():
        return
    app.mount("/_app", BuildAssets(directory=build_dir / "_app"), name="assets")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        candidate = (build_dir / path).resolve()
        if path and candidate.is_file() and build_dir.resolve() in candidate.parents:
            # Scripts are served as text so `irm … | iex` receives a string.
            media = "text/plain; charset=utf-8" if candidate.suffix == ".ps1" else None
            return FileResponse(candidate, media_type=media)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})  # always the latest


app = create_app()
