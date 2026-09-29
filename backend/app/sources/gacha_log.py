"""getGachaLog adapter: wish-history URL → normalized wishes.

The pasted URL holds an authkey. It lives only in memory for the duration of the import,
never in logs, exceptions, the database or reprs.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

import httpx

from app.pity.config import QUERY_GACHA_TYPES

from .common import ImportedWish, SourceError, parse_time

GLOBAL_API = "https://public-operation-hk4e-sg.hoyoverse.com/gacha_info/api/getGachaLog"
CN_API = "https://public-operation-hk4e.mihoyo.com/gacha_info/api/getGachaLog"
PAGE_SIZE = 20

# Parameters we set ourselves on every request.
_OWN_PARAMS = {"gacha_type", "page", "size", "end_id", "begin_id", "lang", "real_gacha_type"}
_URL_RE = re.compile(r"https?://\S+?authkey=\S+")

GACHA_TYPE_LABEL = {
    "100": "Beginners' Wish",
    "200": "Standard Wish",
    "301": "Character Event Wish",
    "302": "Weapon Event Wish",
    "500": "Chronicled Wish",
}


@dataclass(frozen=True)
class WishUrl:
    api: str
    params: dict[str, str] = field(repr=False)
    game_biz: str | None = None

    def __repr__(self) -> str:  # never show the authkey
        return f"WishUrl(api={self.api!r}, game_biz={self.game_biz!r})"


def _split_query(query: str) -> dict[str, str]:
    """Parse a query string without turning '+' into spaces (authkeys contain '+')."""
    out: dict[str, str] = {}
    for part in query.split("&"):
        if not part:
            continue
        key, _, value = part.partition("=")
        out[unquote(key)] = unquote(value)
    return out


def parse_wish_url(text: str) -> WishUrl:
    """Accept anything the user pastes: the page URL, the API URL, or text containing either."""
    match = _URL_RE.search(text.strip())
    if not match:
        raise SourceError(
            "bad_url",
            "That doesn't look like a wish-history link. It should start with https:// "
            "and contain 'authkey='.",
        )
    raw = match.group(0).rstrip("\"'>)]")
    parts = urlsplit(raw)
    query = parts.query.split("#", 1)[0]
    params = _split_query(query)
    if not params.get("authkey"):
        raise SourceError("bad_url", "The link is missing its authkey. Copy the whole link.")

    game_biz = params.get("game_biz")
    host = parts.netloc.lower()
    is_cn = game_biz == "hk4e_cn" or (not game_biz and "mihoyo.com" in host)
    api = CN_API if is_cn else GLOBAL_API
    kept = {k: v for k, v in params.items() if k not in _OWN_PARAMS}
    kept.setdefault("authkey_ver", "1")
    kept.setdefault("sign_type", "2")
    kept.setdefault("auth_appid", "webview_gacha")
    return WishUrl(api=api, params=kept, game_biz=game_biz)


class Throttle:
    """Minimum spacing between requests, shared by every import in the process."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._last + self.min_interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


@dataclass
class FetchProgress:
    gacha_type: str
    label: str
    pages: int
    fetched: int


ProgressFn = Callable[[FetchProgress], Awaitable[None] | None]
StopIdsFn = Callable[[str], Awaitable[set[str]] | set[str]]

_ERRORS = {
    -100: (
        "authkey_invalid",
        "This link isn't valid. Open your wish history in the game again and copy a new link.",
    ),
    -101: (
        "authkey_expired",
        "This link has expired (links last about a day). Open your wish history in the game "
        "again and copy a new link.",
    ),
}


class GachaLogClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        throttle: Throttle,
        rate_limit_backoff: tuple[float, ...] = (5.0, 15.0, 45.0),
        network_retries: int = 3,
    ):
        self.http = http
        self.throttle = throttle
        self.rate_limit_backoff = rate_limit_backoff
        self.network_retries = network_retries

    async def _page(self, url: WishUrl, gacha_type: str, end_id: str) -> dict:
        params = {
            **url.params,
            "gacha_type": gacha_type,
            "size": str(PAGE_SIZE),
            "end_id": end_id,
            "lang": "en-us",
        }
        rate_limited = 0
        network_errors = 0
        while True:
            await self.throttle.wait()
            try:
                resp = await self.http.get(url.api, params=params, timeout=20.0)
                resp.raise_for_status()
                body = resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                network_errors += 1
                if network_errors > self.network_retries:
                    raise SourceError(
                        "network",
                        "Couldn't reach HoYoverse's servers. Check your connection and try again.",
                    ) from _scrubbed(exc)
                await asyncio.sleep(1.5 * network_errors)
                continue

            retcode = body.get("retcode")
            if retcode == 0:
                return body.get("data") or {}
            if retcode == -110:
                if rate_limited >= len(self.rate_limit_backoff):
                    raise SourceError(
                        "rate_limited",
                        "HoYoverse asked us to slow down. Wait a minute, then try again.",
                    )
                await asyncio.sleep(self.rate_limit_backoff[rate_limited])
                rate_limited += 1
                continue
            if retcode in _ERRORS:
                raise SourceError(*_ERRORS[retcode])
            message = str(body.get("message", ""))[:120]
            raise SourceError("api_error", f"HoYoverse returned an error ({retcode}): {message}")

    async def fetch_type(
        self,
        url: WishUrl,
        gacha_type: str,
        stop_ids: StopIdsFn,
        on_progress: ProgressFn | None = None,
    ) -> tuple[str | None, str | None, list[ImportedWish]]:
        """Fetch one banner type newest → oldest, stopping at the first already-stored id.

        Returns (uid, api region, new wishes).
        """
        uid: str | None = None
        region: str | None = None
        known: set[str] | None = None
        out: list[ImportedWish] = []
        end_id = "0"
        pages = 0
        while True:
            data = await self._page(url, gacha_type, end_id)
            region = data.get("region") or region
            items = data.get("list") or []
            pages += 1
            stop = False
            for raw in items:
                wish = _normalize(raw)
                if uid is None:
                    uid = wish.uid
                    known = await _maybe_await(stop_ids(uid))
                if known is not None and wish.id in known:
                    stop = True
                    break
                out.append(wish)
            if on_progress is not None:
                await _maybe_await(
                    on_progress(
                        FetchProgress(gacha_type, GACHA_TYPE_LABEL[gacha_type], pages, len(out))
                    )
                )
            if stop or len(items) < PAGE_SIZE:
                return uid, region, out
            end_id = str(items[-1]["id"])

    async def fetch_all(
        self,
        url: WishUrl,
        stop_ids: StopIdsFn,
        on_progress: ProgressFn | None = None,
        on_type_done: Callable[[str, str | None, str | None, list[ImportedWish]], Awaitable[None]]
        | None = None,
    ) -> tuple[str | None, str | None, list[ImportedWish]]:
        uid: str | None = None
        region: str | None = None
        everything: list[ImportedWish] = []
        for gacha_type in QUERY_GACHA_TYPES:
            t_uid, t_region, wishes = await self.fetch_type(url, gacha_type, stop_ids, on_progress)
            uid = uid or t_uid
            region = region or t_region
            if uid and t_uid and t_uid != uid:
                raise SourceError("uid_mismatch", "The link returned wishes from two accounts.")
            everything.extend(wishes)
            if on_type_done is not None:
                await on_type_done(gacha_type, uid, region, wishes)
        return uid, region, everything


def _normalize(raw: dict) -> ImportedWish:
    try:
        return ImportedWish(
            id=str(raw["id"]),
            uid=str(raw["uid"]),
            gacha_type=str(raw["gacha_type"]),
            time=parse_time(str(raw["time"])),
            name=str(raw["name"]),
            item_type=str(raw["item_type"]),
            rank=int(raw["rank_type"]),
            item_id=str(raw.get("item_id") or "") or None,
        )
    except (KeyError, ValueError) as exc:
        raise SourceError("bad_data", "HoYoverse returned a wish record we couldn't read.") from exc


def _scrubbed(exc: Exception) -> Exception:
    """httpx errors embed the request URL (with the authkey); keep only the type."""
    return RuntimeError(type(exc).__name__)


async def _maybe_await(value):
    if asyncio.iscoroutine(value) or isinstance(value, asyncio.Future):
        return await value
    return value
