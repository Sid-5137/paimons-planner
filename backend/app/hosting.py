"""Protection for the hosted (friends) site: per-visitor rate limits, a request size cap, and
security headers.

The limits only apply in hosted mode; the size cap and headers always do. A visitor is
their IP address, taken from the proxy's header when the site runs behind a tunnel or proxy
(settings.client_ip_header, e.g. Cloudflare's CF-Connecting-IP), else from the connection.
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.settings import Settings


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
    Limit("login", "POST", re.compile(r"^/api/link/(login|cookies)$"), 30, HOUR),
    Limit("sync", "POST", re.compile(r"^/api/link/\d+/sync$"), 20, HOUR),
    Limit("lookup", "POST", re.compile(r"^/api/enka/"), 30, HOUR),
    Limit("feedback", "POST", re.compile(r"^/api/feedback$"), 10, HOUR),
    Limit("api", "*", re.compile(r"^/api/"), 900, 300),
)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class RateLimiter:
    """Sliding-window counts per (rule, visitor), in memory (one server process)."""

    def __init__(self, limits: tuple[Limit, ...] = LIMITS, clock=time.monotonic):
        self.limits = limits
        self.clock = clock
        self.hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, method: str, path: str, visitor: str) -> int | None:
        """None if allowed (and counted), else seconds until the visitor may retry."""
        now = self.clock()
        matched = [
            lim for lim in self.limits if (lim.method in ("*", method)) and lim.path.search(path)
        ]
        for lim in matched:
            window = self.hits[(lim.name, visitor)]
            while window and now - window[0] >= lim.seconds:
                window.popleft()
            if len(window) >= lim.count:
                return int(lim.seconds - (now - window[0])) + 1
        for lim in matched:
            self.hits[(lim.name, visitor)].append(now)
        if len(self.hits) > 50_000:  # forget idle visitors so memory stays small
            for key in [k for k, v in self.hits.items() if not v]:
                del self.hits[key]
        return None


def visitor(request: Request, cfg: Settings) -> str:
    if cfg.client_ip_header:
        forwarded = request.headers.get(cfg.client_ip_header)
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def install(app: FastAPI, cfg: Settings) -> None:
    limiter = RateLimiter()
    app.state.rate_limiter = limiter
    max_bytes = int(cfg.max_body_mb * 1024 * 1024)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > max_bytes:
            return JSONResponse(
                {"code": "too_large", "message": "That upload is too big."}, status_code=413
            )
        if cfg.mode == "hosted":
            wait = limiter.check(request.method, request.url.path, visitor(request, cfg))
            if wait is not None:
                return JSONResponse(
                    {
                        "code": "rate_limited",
                        "message": "Too many requests from you just now. Try again in a few "
                        "minutes.",
                    },
                    status_code=429,
                    headers={"Retry-After": str(wait)},
                )
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if cfg.mode == "hosted":
            response.headers.setdefault("Strict-Transport-Security", "max-age=15552000")
        return response
