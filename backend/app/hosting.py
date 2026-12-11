"""Protection for the hosted (friends) site: per-visitor rate limits, a request size cap, and
security headers.

The limits only apply to hosted-mode requests (the friends' address when app.serve runs
both); the size cap and headers always do. A visitor is
their IP address, taken from the proxy's header when the site runs behind a tunnel or proxy
(settings.client_ip_header, e.g. Cloudflare's CF-Connecting-IP), else from the connection.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.settings import Settings, request_mode


@dataclass(frozen=True)
class Limit:
    name: str
    method: str
    path: re.Pattern[str]
    count: int
    seconds: int


HOUR = 3600
# Checked in order; a request counts against every rule it matches.
LIMITS = (
    Limit("new_profile", "POST", re.compile(r"^/api/profile$"), 10, HOUR),
    Limit("import", "POST", re.compile(r"^/api/imports|^/api/accounts/\d+/good$"), 20, HOUR),
    # One login can take several steps (password, captcha, email code).
    Limit("login", "POST", re.compile(r"^/api/link/(login|cookies|helper)$"), 60, HOUR),
    Limit("helper_code", "POST", re.compile(r"^/api/link/helper-code$"), 20, HOUR),
    Limit("sync", "POST", re.compile(r"^/api/link/\d+/sync$"), 20, HOUR),
    Limit("lookup", "POST", re.compile(r"^/api/enka/"), 30, HOUR),
    Limit("feedback", "POST", re.compile(r"^/api/feedback$"), 10, HOUR),
    Limit("admin_passcode", "POST", re.compile(r"^/api/admin/session$"), 10, HOUR),
    # Opening a map spot asks HoYoLAB for its note (cached), so fewer than other reads.
    Limit("map_spot", "GET", re.compile(r"^/api/map/\d+/spots/"), 150, 300),
    Limit("api", "*", re.compile(r"^/api/"), 900, 300),
)
# The browser helper posts here from its own page; it must be able to read every answer,
# including "too many tries", so those carry the same open CORS header as the route's own.
HELPER_PATH = "/api/link/helper"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


# The only names the owner's address answers to: it needs no key, so another site's page
# mustn't reach it through a name of its own.
OWNER_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
VISITORS_KEPT = 50_000


class RateLimiter:
    """Sliding-window counts per (rule, visitor), in memory (one server process)."""

    def __init__(self, limits: tuple[Limit, ...] = LIMITS, clock=time.monotonic):
        self.limits = limits
        self.clock = clock
        self.hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def _matching(self, method: str, path: str) -> list[Limit]:
        return [
            lim for lim in self.limits if (lim.method in ("*", method)) and lim.path.search(path)
        ]

    def refund(self, method: str, path: str, visitor: str) -> None:
        """Take back a counted request (it failed on our side, so it shouldn't count)."""
        for lim in self._matching(method, path):
            window = self.hits.get((lim.name, visitor))
            if window:
                window.pop()

    def check(self, method: str, path: str, visitor: str) -> int | None:
        """None if allowed (and counted), else seconds until the visitor may retry."""
        now = self.clock()
        matched = self._matching(method, path)
        for lim in matched:
            window = self.hits[(lim.name, visitor)]
            while window and now - window[0] >= lim.seconds:
                window.popleft()
            if len(window) >= lim.count:
                return int(lim.seconds - (now - window[0])) + 1
        for lim in matched:
            self.hits[(lim.name, visitor)].append(now)
        if len(self.hits) > VISITORS_KEPT:  # forget idle visitors so memory stays small
            longest = max(lim.seconds for lim in self.limits)
            for key in [k for k, v in self.hits.items() if not v or now - v[-1] >= longest]:
                del self.hits[key]
        return None


def visitor(request: Request, cfg: Settings) -> str:
    if cfg.client_ip_header:
        forwarded = request.headers.get(cfg.client_ip_header)
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _hostname(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def from_this_computer(request: Request, cfg: Settings) -> bool:
    """Whether a request to the owner's address really is the owner's: asked for by one of
    this computer's own names, and not sent by another site's page."""
    if _hostname("//" + request.headers.get("host", "")) not in OWNER_HOSTS:
        return False
    origin = request.headers.get("origin")
    if origin is None or request.method in ("GET", "HEAD", "OPTIONS"):
        return True
    return (
        request.url.path == HELPER_PATH  # the browser helper: it brings a one-time code
        or origin in cfg.cors_origins
        or _hostname(origin) in OWNER_HOSTS
    )


def install(app: FastAPI, cfg: Settings) -> None:
    limiter = RateLimiter()
    app.state.rate_limiter = limiter
    max_bytes = int(cfg.max_body_mb * 1024 * 1024)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        helper = request.url.path == HELPER_PATH
        cors = {"Access-Control-Allow-Origin": "*"} if helper else {}
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_bytes:
            return JSONResponse(
                {"code": "too_large", "message": "That upload is too big."},
                status_code=413,
                headers=cors,
            )
        who = visitor(request, cfg)
        hosted = request_mode(request.scope, cfg) == "hosted"
        if not hosted and not from_this_computer(request, cfg):
            return JSONResponse(
                {"code": "wrong_address", "message": "Open the planner at http://localhost:8000."},
                status_code=403,
            )
        if hosted and length is None and "transfer-encoding" in request.headers:
            # Its size can't be checked before it's all in memory. Browsers always say.
            return JSONResponse(
                {"code": "length_required", "message": "That upload didn't say how big it is."},
                status_code=411,
                headers=cors,
            )
        counted = hosted
        if counted:
            wait = limiter.check(request.method, request.url.path, who)
            if wait is not None:
                minutes = max(1, round(wait / 60))
                return JSONResponse(
                    {
                        "code": "rate_limited",
                        "message": "Too many tries from you in a short time. Please wait about "
                        f"{minutes} minute{'s' if minutes != 1 else ''} and try again.",
                    },
                    status_code=429,
                    headers={"Retry-After": str(wait), **cors},
                )
        try:
            response = await call_next(request)
        except Exception:
            if counted:  # our crash: don't hold it against the visitor
                limiter.refund(request.method, request.url.path, who)
            raise
        if counted and response.status_code >= 500:
            limiter.refund(request.method, request.url.path, who)
        for name, value in {**SECURITY_HEADERS, **cors}.items():
            response.headers.setdefault(name, value)
        if hosted:
            response.headers.setdefault("Strict-Transport-Security", "max-age=15552000")
        return response
