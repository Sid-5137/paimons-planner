"""HoYoLAB adapter (genshin.py): account linking, wish authkeys and the character roster.

Global (overseas) accounts only. Cookies and passwords are credentials: they never reach
logs, exception messages, reprs or the database unencrypted. The password isn't kept at
all; the browser resends it on each login step.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import genshin
from genshin.client import routes
from genshin.client.components.auth import server as gt_server
from genshin.models import (
    ActionTicket,
    AppLoginResult,
    SessionMMT,
    SessionMMTResult,
    SessionMMTv4,
    SessionMMTv4Result,
)
from genshin.utility import auth as auth_utility
from genshin.utility import ds as ds_utility

from .common import SourceError

log = logging.getLogger(__name__)
LOGIN_TTL_SECONDS = 15 * 60
# HoYoverse limits how many verification emails an account gets, and every request past the
# limit makes its wait longer. So, per account (remembered in the database: a restart or an
# update mustn't forget):
#   - a code emailed in the last CODE_REUSE_SECONDS is reused, from any browser, and no new
#     one is asked for in that time;
#   - the site asks for at most CODES_PER_DAY codes in 24 hours;
#   - after HoYoverse says "too many codes", nothing is asked for CODE_PAUSE_SECONDS.
CODE_REUSE_SECONDS = 15 * 60
CODES_PER_DAY = 3
DAY_SECONDS = 24 * 3600
CODE_PAUSE_SECONDS = 12 * 3600
WAYS_WITHOUT_CODES = (
    "Meanwhile, on a computer you can link with the browser helper (no code needed), or see "
    "your characters with just your UID."
)


def _wait_text(seconds: float) -> str:
    if seconds < 3600:
        minutes = max(1, math.ceil(seconds / 60))
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = max(1, round(seconds / 3600))
    return f"about {hours} hour{'s' if hours != 1 else ''}"


def code_limit_message(seconds_left: float) -> str:
    return (
        "HoYoverse has stopped emailing verification codes to this account for now, because "
        "many were requested. Please wait before trying again (every try makes HoYoverse's "
        f"wait longer): this site won't ask again for {_wait_text(seconds_left)}. "
        + WAYS_WITHOUT_CODES
    )


ROSTER_COOKIES = ("ltoken_v2", "ltuid_v2")
WISH_COOKIES = ("cookie_token_v2", "account_id_v2", "account_mid_v2")
KNOWN_COOKIES = (
    "stoken",
    "ltoken_v2",
    "ltuid_v2",
    "ltmid_v2",
    "cookie_token_v2",
    "account_id_v2",
    "account_mid_v2",
)
GT_SCRIPTS = {"v3": gt_server.GT_V3_URL, "v4": gt_server.GT_V4_URL}

CookieHook = Callable[[dict[str, str]], Awaitable[None] | None]


def make_client(cookies: dict[str, str] | None = None, hook: CookieHook | None = None):
    return genshin.Client(
        cookies or None,
        game=genshin.Game.GENSHIN,
        region=genshin.Region.OVERSEAS,
        lang="en-us",
        on_cookie_update=hook,
    )


# --- Password login (HoYoLAB app endpoint, step by step) ---------------------------------


@dataclass
class LoginFlow:
    id: str
    device_id: str
    created: float = field(default_factory=time.time)
    stage: str = "password"  # password | login_captcha | email_captcha | email_code
    mmt: SessionMMT | SessionMMTv4 | None = None
    ticket: ActionTicket | None = None


def new_device_id() -> str:
    return genshin.Client.generate_app_device_id()


class CodeGuard(Protocol):
    """Where each account's code history lives: {"codes": [times], "paused_until": time}."""

    def get(self, key: str) -> dict[str, Any]: ...
    def put(self, key: str, state: dict[str, Any]) -> None: ...


class MemoryGuard:
    """Code history in memory (tests; the app keeps it in the database)."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any]:
        return dict(self.rows.get(key) or {})

    def put(self, key: str, state: dict[str, Any]) -> None:
        self.rows[key] = state


class LoginFlows:
    """In-progress logins. Holds only HoYoverse's challenge state, never the password.

    Also keeps each account's email-code history (see CODE_REUSE_SECONDS above): the times in
    `guard`, which outlives restarts; the last code's ticket in memory only (it's short-lived).
    Accounts are known only by a hash of the login name.
    """

    def __init__(
        self, clock: Callable[[], float] = time.time, guard: CodeGuard | None = None
    ) -> None:
        self._flows: dict[str, LoginFlow] = {}
        self.clock = clock
        self.guard = guard or MemoryGuard()
        self._sent: dict[str, tuple[ActionTicket, str, float]] = {}  # key → ticket, device, when

    @staticmethod
    def account_key(account: str) -> str:
        return hashlib.sha256(account.strip().lower().encode()).hexdigest()

    def _codes(self, state: dict[str, Any]) -> list[float]:
        now = self.clock()
        return [t for t in state.get("codes") or [] if now - t < DAY_SECONDS]

    def code_sent(self, key: str, ticket: ActionTicket, device_id: str) -> None:
        now = self.clock()
        self._sent[key] = (ticket, device_id, now)
        state = self.guard.get(key)
        self.guard.put(key, {**state, "codes": [*self._codes(state), now]})

    def recent_code(self, key: str) -> tuple[ActionTicket, str] | None:
        """The ticket and device of a code emailed minutes ago (from any browser)."""
        found = self._sent.get(key)
        if found and self.clock() - found[2] < CODE_REUSE_SECONDS:
            return found[0], found[1]
        return None

    def check_can_send(self, key: str) -> None:
        """Before asking HoYoverse to email a new code: within the site's own limits?"""
        codes = self._codes(self.guard.get(key))
        now = self.clock()
        if codes and now - max(codes) < CODE_REUSE_SECONDS:
            wait = CODE_REUSE_SECONDS - (now - max(codes))
            raise SourceError(
                "code_recent",
                "HoYoverse emailed this account a code a few minutes ago. Enter that code if "
                "you have it on screen; otherwise, to stay under HoYoverse's limit, ask for a "
                f"new one in {_wait_text(wait)}.",
            )
        if len(codes) >= CODES_PER_DAY:
            wait = DAY_SECONDS - (now - min(codes))
            raise SourceError(
                "code_rate_limited",
                f"This site has already asked HoYoverse for {CODES_PER_DAY} codes for this "
                "account today, so it won't ask again for "
                f"{_wait_text(wait)} (HoYoverse blocks accounts that get many). "
                + WAYS_WITHOUT_CODES,
            )

    def forget_code(self, key: str) -> None:
        self._sent.pop(key, None)

    def pause(self, key: str) -> None:
        self._sent.pop(key, None)
        state = self.guard.get(key)
        self.guard.put(key, {**state, "paused_until": self.clock() + CODE_PAUSE_SECONDS})

    def check_paused(self, key: str) -> None:
        until = self.guard.get(key).get("paused_until")
        if until and self.clock() < until:
            raise SourceError("code_rate_limited", code_limit_message(until - self.clock()))

    def get_or_create(self, flow_id: str | None, device_id: str | None = None) -> LoginFlow:
        self._expire()
        if flow_id and flow_id in self._flows:
            return self._flows[flow_id]
        flow = LoginFlow(
            id=secrets.token_urlsafe(12),
            device_id=device_id or new_device_id(),
            created=self.clock(),
        )
        self._flows[flow.id] = flow
        return flow

    def finish(self, flow_id: str) -> None:
        self._flows.pop(flow_id, None)

    def _expire(self) -> None:
        clock = self.clock()
        for key in [k for k, f in self._flows.items() if f.created < clock - LOGIN_TTL_SECONDS]:
            del self._flows[key]
        for key in [k for k, v in self._sent.items() if clock - v[2] >= CODE_REUSE_SECONDS]:
            del self._sent[key]


@dataclass
class LoginStep:
    status: str  # captcha | email_code | linked
    flow_id: str | None = None
    captcha: dict[str, Any] | None = None
    cookies: dict[str, str] | None = field(default=None, repr=False)
    note: str | None = None  # a word for the person, e.g. "use the code we already sent"


def _captcha_view(mmt: SessionMMT | SessionMMTv4, for_app_login: bool) -> dict[str, Any]:
    """What the browser needs to show the Geetest widget (mirrors genshin.py's page)."""
    if isinstance(mmt, SessionMMTv4):
        return {
            "version": 4,
            "captcha_id": mmt.captcha_id,
            "risk_type": mmt.risk_type,
            "session_id": mmt.session_id,
            "api_server": gt_server.HOYOLAB_GT_SERVER,
            "for_new_os_app": for_app_login,
        }
    return {
        "version": 3,
        "gt": mmt.gt,
        "challenge": mmt.challenge,
        "new_captcha": mmt.new_captcha,
        "session_id": mmt.session_id,
        "api_server": "api-na.geetest.com",
    }


def _captcha_result(
    mmt: SessionMMT | SessionMMTv4 | None, data: dict[str, Any] | None
) -> SessionMMTResult | SessionMMTv4Result:
    if mmt is None or not data:
        raise SourceError("captcha_required", "Please complete the captcha first.")
    fields = {k: str(v) for k, v in data.items() if k != "session_id"}
    try:
        if isinstance(mmt, SessionMMTv4):
            return SessionMMTv4Result(**fields, session_id=mmt.session_id)
        return SessionMMTResult(**fields, session_id=mmt.session_id)
    except Exception as exc:  # noqa: BLE001  (pydantic validation)
        raise SourceError(
            "captcha_invalid", "The captcha answer was incomplete. Try again."
        ) from exc


# --- The app-login request ----------------------------------------------------------------
#
# Our copy of genshin.py's Client._app_login (pinned commit), because that one crashes with a
# TypeError when HoYoverse answers "OK" without a login token (it then wants an extra step we
# don't support). Here that becomes a clear message, and the reply's shape (field names only,
# never values) is logged so the case can be supported later.

EXTRA_STEP = SourceError(
    "login_extra_step",
    "HoYoverse wants an extra security check for this account that this site can't do yet. "
    "Log in once at hoyolab.com in your browser (finish any check it asks for), then try "
    "again here. On a computer, the browser helper avoids this; on a phone, you can look up "
    "your UID instead.",
)


def _shape(value: Any, depth: int = 0) -> Any:
    """Field names and value types of a reply, with no values (safe to log)."""
    if isinstance(value, dict) and depth < 3:
        return {k: _shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return f"list[{len(value)}]"
    return type(value).__name__


async def app_login(
    client: genshin.Client,
    account: str,
    password: str,
    *,
    device_id: str,
    mmt_result: SessionMMTResult | SessionMMTv4Result | None = None,
    ticket: ActionTicket | None = None,
) -> AppLoginResult | SessionMMT | SessionMMTv4 | ActionTicket:
    headers = {**auth_utility.APP_LOGIN_HEADERS, "x-rpc-device_id": device_id}
    if mmt_result:
        headers["x-rpc-aigis"] = mmt_result.to_aigis_header()
    if ticket:
        headers["x-rpc-verify"] = ticket.to_rpc_verify_header()
    payload = {
        "account": auth_utility.encrypt_credentials(account, 1),
        "password": auth_utility.encrypt_credentials(password, 1),
    }
    headers["ds"] = ds_utility.generate_app_login_ds(payload)
    resp = await client.cookie_manager._raw_request(
        "POST", routes.APP_LOGIN_URL.get_url(), json=payload, headers=headers
    )
    body = resp.data or {}
    retcode = body.get("retcode")
    if retcode == -3101:  # captcha
        aigis = json.loads(resp.headers["x-rpc-aigis"])
        if isinstance(aigis["data"], str):
            aigis["data"] = json.loads(aigis["data"])
        if aigis["data"].get("use_v4"):
            return SessionMMTv4(**aigis["data"], session_id=aigis["session_id"])
        return SessionMMT(**aigis)
    if retcode == -3239 or (resp.headers.get("x-rpc-verify") and not ticket):
        return ActionTicket(**json.loads(resp.headers["x-rpc-verify"]))  # email check
    data = body.get("data")
    if not data:
        genshin.errors.raise_for_retcode(body)
    token = (data.get("token") or {}).get("token")
    user = data.get("user_info") or {}
    if not token or not user.get("aid"):
        log.warning(
            "HoYoverse login reply without a token: retcode=%s message=%r shape=%s",
            retcode,
            body.get("message"),
            _shape(data),
        )
        raise EXTRA_STEP
    cookies = {
        "stoken": token,
        "ltuid_v2": user["aid"],
        "ltmid_v2": user["mid"],
        "account_id_v2": user["aid"],
        "account_mid_v2": user["mid"],
    }
    client.set_cookies(cookies)
    return AppLoginResult(**cookies)


async def login_step(
    flows: LoginFlows,
    account: str,
    password: str,
    *,
    flow_id: str | None = None,
    captcha: dict[str, Any] | None = None,
    email_code: str | None = None,
    device_id: str | None = None,
    new_code: bool = False,
) -> LoginStep:
    key = flows.account_key(account)
    flows.check_paused(key)  # HoYoverse refused codes for this account not long ago
    if new_code:  # "Email me a new code": checked first, so a refusal keeps the code sent
        flows.check_can_send(key)
        flows.forget_code(key)
        flows.finish(flow_id or "")
        flow_id = None
    flow = flows.get_or_create(flow_id, device_id)
    client = make_client()
    try:
        if flow.stage == "email_code":
            if not email_code or not email_code.strip():
                raise SourceError("code_required", "Enter the code HoYoverse emailed you.")
            try:
                await client._verify_email(email_code.strip(), flow.ticket)
            except genshin.errors.GenshinException:
                # Keep this login and its code: a typo mustn't cost another email.
                raise SourceError(
                    "code_wrong",
                    "That code didn't work. Check the newest email from HoYoverse (and your "
                    "spam folder) and type it again.",
                ) from None
            result = await app_login(
                client, account, password, device_id=flow.device_id, ticket=flow.ticket
            )
        elif flow.stage == "email_captcha":
            again = await client._send_verification_email(
                flow.ticket, mmt_result=_captcha_result(flow.mmt, captcha)
            )
            if again is not None:
                flow.mmt = again
                return LoginStep("captcha", flow.id, _captcha_view(again, for_app_login=False))
            flows.code_sent(key, flow.ticket, flow.device_id)
            flow.stage = "email_code"
            return LoginStep("email_code", flow.id)
        elif flow.stage == "login_captcha":
            result = await app_login(
                client,
                account,
                password,
                device_id=flow.device_id,
                mmt_result=_captcha_result(flow.mmt, captcha),
            )
        else:
            result = await app_login(client, account, password, device_id=flow.device_id)
    except SourceError:
        raise
    except genshin.errors.GenshinException as exc:
        flows.finish(flow.id)
        raise _code_aware(flows, key, friendly_error(exc)) from None

    if isinstance(result, SessionMMT | SessionMMTv4):
        flow.stage, flow.mmt = "login_captcha", result
        return LoginStep("captcha", flow.id, _captcha_view(result, for_app_login=True))

    if isinstance(result, ActionTicket):
        earlier = flows.recent_code(key)
        if earlier is not None:  # a code was emailed minutes ago: use it, don't ask for another
            # Finish on the device that code was for (the code check itself is device-free).
            (flow.ticket, flow.device_id), flow.stage = earlier, "email_code"
            return LoginStep(
                "email_code",
                flow.id,
                note="HoYoverse already emailed you a code a few minutes ago. Enter that one "
                "(check your spam folder too).",
            )
        try:
            flows.check_can_send(key)
        except SourceError:
            flows.finish(flow.id)
            raise
        flow.ticket = result
        try:
            mmt = await client._send_verification_email(result)
        except genshin.errors.GenshinException as exc:
            flows.finish(flow.id)
            raise _code_aware(flows, key, friendly_error(exc)) from None
        if mmt is not None:
            flow.stage, flow.mmt = "email_captcha", mmt
            return LoginStep("captcha", flow.id, _captcha_view(mmt, for_app_login=False))
        flows.code_sent(key, result, flow.device_id)
        flow.stage = "email_code"
        return LoginStep("email_code", flow.id)

    assert isinstance(result, AppLoginResult)
    cookies = {k: str(v) for k, v in result.model_dump().items() if v}
    try:
        cookies.update(await genshin.fetch_cookie_with_stoken_v2(cookies, token_types=[2, 4]))
    except genshin.errors.GenshinException as exc:
        raise friendly_error(exc) from None
    finally:
        flows.finish(flow.id)
    flows.forget_code(key)
    return LoginStep("linked", cookies=cookies)


def _code_aware(flows: LoginFlows, key: str, error: SourceError) -> SourceError:
    """HoYoverse refused to send more codes: stop asking for this account for a while."""
    if error.code == "code_rate_limited":
        flows.pause(key)
        return SourceError("code_rate_limited", code_limit_message(CODE_PAUSE_SECONDS))
    return error


# --- Cookie paste ------------------------------------------------------------------------


def parse_cookie_text(text: str) -> dict[str, str]:
    """Accept 'a=1; b=2', one 'name value' / 'name=value' / 'name: value' per line, or JSON."""
    text = text.strip()
    found: dict[str, str] = {}
    if text.startswith("{"):
        import json

        try:
            data = json.loads(text)
        except ValueError:
            data = {}
        found = {str(k): str(v) for k, v in data.items()}
    else:
        for chunk in text.replace("\r", "\n").replace(";", "\n").split("\n"):
            chunk = chunk.strip()
            if not chunk:
                continue
            for sep in ("=", ":", "\t", " "):
                if sep in chunk:
                    name, _, value = chunk.partition(sep)
                    found[name.strip()] = value.strip().strip('"')
                    break
    return {k: v for k, v in found.items() if k in KNOWN_COOKIES and v}


def check_cookie_set(cookies: dict[str, str]) -> None:
    if not all(cookies.get(k) for k in ROSTER_COOKIES) and not all(
        cookies.get(k) for k in WISH_COOKIES
    ):
        raise SourceError(
            "bad_cookies",
            "Those cookies aren't enough. You need at least ltoken_v2 and ltuid_v2 (characters) "
            "and cookie_token_v2, account_id_v2 and account_mid_v2 (wishes).",
        )
    ids = {cookies[k] for k in ("ltuid_v2", "account_id_v2") if cookies.get(k)}
    if len(ids) > 1:
        raise SourceError(
            "bad_cookies",
            "Those cookies are from two different HoYoverse accounts. Copy them again, all from "
            "the same login.",
        )


def can_fetch_wishes(cookies: dict[str, str]) -> bool:
    return bool(cookies.get("stoken")) or all(cookies.get(k) for k in WISH_COOKIES)


def can_fetch_roster(cookies: dict[str, str]) -> bool:
    return bool(cookies.get("stoken")) or all(cookies.get(k) for k in ROSTER_COOKIES)


def hoyolab_id(cookies: dict[str, str]) -> str:
    return cookies.get("account_id_v2") or cookies.get("ltuid_v2") or ""


# --- Data --------------------------------------------------------------------------------


async def genshin_accounts(cookies: dict[str, str]) -> list[dict[str, Any]]:
    client = make_client(cookies)
    try:
        accounts = await client.get_game_accounts()
    except genshin.errors.GenshinException as exc:
        raise friendly_error(exc) from None
    return [
        {
            "uid": str(a.uid),
            "nickname": a.nickname,
            "level": a.level,
            "server": a.server,
            "server_name": a.server_name,
        }
        for a in accounts
        if a.game_biz.startswith("hk4e")
    ]


async def refresh_tokens(cookies: dict[str, str]) -> dict[str, str]:
    """Mint fresh ltoken_v2 / cookie_token_v2 from the stoken (password links only)."""
    if not cookies.get("stoken"):
        raise SourceError(
            "link_expired", "Your HoYoverse link has expired. Please link your account again."
        )
    try:
        fresh = await genshin.fetch_cookie_with_stoken_v2(cookies, token_types=[2, 4])
    except genshin.errors.GenshinException as exc:
        raise SourceError(
            "link_expired", "Your HoYoverse link has expired. Please link your account again."
        ) from exc
    return {**cookies, **fresh}


async def wish_authkey(
    cookies: dict[str, str], uid: str, on_refresh: CookieHook | None = None
) -> tuple[str, dict[str, str]]:
    """A fresh 24-hour wish-history authkey for `uid`. Returns (authkey, possibly-new cookies)."""
    if not can_fetch_wishes(cookies):
        raise SourceError(
            "no_wish_access",
            "This link can't read wishes: it needs cookie_token_v2. Link with your password, "
            "or paste cookies that include cookie_token_v2.",
        )
    for attempt in (1, 2):
        if not cookies.get("cookie_token_v2"):
            cookies = await refresh_tokens(cookies)
            if on_refresh:
                await _maybe_await(on_refresh(cookies))
        try:
            return await make_client(cookies).fetch_authkey(int(uid)), cookies
        except genshin.errors.InvalidCookies:
            if attempt == 2 or not cookies.get("stoken"):
                raise SourceError(
                    "link_expired",
                    "Your HoYoverse link has expired. Please link your account again.",
                ) from None
            cookies = {k: v for k, v in cookies.items() if k != "cookie_token_v2"}
        except genshin.errors.GenshinException as exc:
            raise friendly_error(exc) from None
    raise AssertionError("unreachable")


async def fetch_roster(cookies: dict[str, str], uid: str) -> list[dict[str, Any]]:
    """Every owned character with level, constellations, talents, weapon and artifacts."""
    client = make_client(cookies)
    try:
        detail = await client.get_genshin_detailed_characters(int(uid))
    except genshin.errors.DataNotPublic:
        raise SourceError(
            "roster_private",
            "HoYoLAB is hiding your characters. In the HoYoLAB app open Battle Chronicle → "
            "Settings and turn on 'Show Character Details', then sync again.",
        ) from None
    except genshin.errors.GenshinException as exc:
        raise friendly_error(exc) from None
    return [normalize_character(c) for c in detail.characters]


def normalize_character(c) -> dict[str, Any]:
    stats: dict[str, str] = {}
    for group in (
        c.base_properties,
        c.selected_properties,
        c.extra_properties,
        c.element_properties,
    ):
        for prop in group:
            stats.setdefault(prop.info.name, prop.final)
    return {
        "id": str(c.id),
        "name": c.name,
        "element": c.element,
        "rarity": c.rarity,
        "level": c.level,
        "constellation": c.constellation,
        "friendship": c.friendship,
        "weapon": {
            "name": c.weapon.name,
            "rarity": c.weapon.rarity,
            "level": c.weapon.level,
            "refinement": c.weapon.refinement,
            "main_stat": _prop(c.weapon.main_stat),
            "sub_stat": _prop(c.weapon.sub_stat) if c.weapon.sub_stat else None,
        },
        "talents": [
            {"name": s.name, "level": s.level}
            for s in c.skills
            if s.skill_type == 1 and s.is_unlocked
        ],
        "artifacts": [
            {
                "slot": a.pos,
                "slot_name": a.pos_name,
                "name": a.name,
                "set": a.set.name,
                "rarity": a.rarity,
                "level": a.level,
                "main_stat": {"name": a.main_stat.info.name, "value": a.main_stat.value},
                "sub_stats": [
                    {"name": s.info.name, "value": s.value, "rolls": s.times} for s in a.sub_stats
                ],
            }
            for a in c.artifacts
        ],
        "stats": stats,
    }


def _prop(p) -> dict[str, str]:
    return {"name": p.info.name, "value": p.final}


def friendly_error(exc: genshin.errors.GenshinException) -> SourceError:
    errors = genshin.errors
    mapping: list[tuple[type, str, str]] = [
        (errors.AccountLoginFail, "wrong_password", "Wrong email/username or password."),
        (
            errors.AccountDoesNotExist,
            "no_account",
            "No HoYoverse account uses that email/username.",
        ),
        (
            errors.VerificationCodeRateLimited,
            "code_rate_limited",
            "Too many verification codes were requested. Wait a while and try again.",
        ),
        (
            errors.AccountHasLocked,
            "locked",
            "HoYoverse temporarily locked sign-in after failed attempts. Try again later.",
        ),
        (
            errors.InvalidCookies,
            "bad_cookies",
            "HoYoverse didn't accept that login. Log in to hoyolab.com again, then link again.",
        ),
        (errors.GeetestError, "captcha_failed", "The captcha didn't go through. Please try again."),
    ]
    for cls, code, message in mapping:
        if isinstance(exc, cls):
            return SourceError(code, message)
    retcode = getattr(exc, "retcode", "?")
    if retcode in (-3104, -3006):
        return SourceError(
            "blocked", "HoYoverse refused the sign-in right now. Wait a few minutes and retry."
        )
    return SourceError("hoyolab_error", f"HoYoverse returned an error ({retcode}). Try again.")


async def _maybe_await(value):
    if hasattr(value, "__await__"):
        return await value
    return value


# --- Live status: real-time notes + traveler's diary --------------------------------------


async def fetch_status(cookies: dict[str, str], uid: str) -> dict[str, Any]:
    """Resin, commissions, realm currency etc. plus this month's primogem income.

    Never flips HoYoLAB privacy switches for the user (autoauth=False); if notes are hidden
    we say how to turn them on instead. Each half fails independently.
    """
    from datetime import UTC, datetime

    client = make_client(cookies)
    now = datetime.now(UTC)
    out: dict[str, Any] = {"fetched_at": now.isoformat().replace("+00:00", "Z")}

    def at(delta) -> str | None:
        if delta is None:
            return None
        return (now + delta).isoformat().replace("+00:00", "Z")

    try:
        n = await client.get_genshin_notes(int(uid), autoauth=False)
        out["notes"] = {
            "resin": n.current_resin,
            "max_resin": n.max_resin,
            "resin_full_at": at(n.remaining_resin_recovery_time),
            "commissions_done": n.completed_commissions,
            "commissions_total": n.max_commissions,
            "commission_reward_claimed": n.claimed_commission_reward,
            "weekly_boss_discounts_left": n.remaining_resin_discounts,
            "weekly_boss_discounts_max": n.max_resin_discounts,
            "realm_currency": n.current_realm_currency,
            "max_realm_currency": n.max_realm_currency,
            "realm_full_at": at(n.remaining_realm_currency_recovery_time),
            "expeditions_done": sum(1 for e in n.expeditions if e.finished),
            "expeditions_active": len(n.expeditions),
            "max_expeditions": n.max_expeditions,
            "transformer_ready_at": at(n.remaining_transformer_recovery_time),
        }
    except genshin.errors.GenshinException as exc:
        hidden = isinstance(exc, genshin.errors.DataNotPublic) or "not enabled" in str(exc)
        out["notes_error"] = (
            "Turn on 'Real-Time Notes' in HoYoLAB → Battle Chronicle → Settings to see resin "
            "and commissions here."
            if hidden
            else friendly_error(exc).message
        )
    try:
        d = await client.get_genshin_diary(int(uid))
        out["diary"] = {
            "month": getattr(d, "month", None),
            "month_primogems": d.data.current_primogems,
            "last_month_primogems": d.data.last_primogems,
            "month_mora": d.data.current_mora,
            "today_primogems": d.day_data.current_primogems,
        }
    except genshin.errors.GenshinException as exc:
        out["diary_error"] = friendly_error(exc).message
    return out


# --- Exploration (Battle Chronicle) --------------------------------------------------------

PROGRESS_HIDDEN = (
    "Turn on your Battle Chronicle in HoYoLAB (Battle Chronicle → Settings) to see your "
    "chests, oculi and exploration here."
)


async def fetch_progress(cookies: dict[str, str], uid: str) -> dict[str, Any]:
    """Chests opened and oculi found by kind, and how much of each region is explored.

    Read raw, so counters HoYoLAB adds later (a new oculus) come through without a library
    update. Never changes the player's privacy settings.
    """
    from datetime import UTC, datetime

    client = make_client(cookies)
    try:
        data = await client._request_genshin_record(
            "index", int(uid), payload={"avatar_list_type": 0}
        )
    except genshin.errors.DataNotPublic:
        raise SourceError("hidden", PROGRESS_HIDDEN) from None
    except genshin.errors.GenshinException as exc:
        raise friendly_error(exc) from None

    def percent(raw: Any) -> float:
        return round(float(raw or 0) / 10, 1)

    stats = {
        k: v
        for k, v in (data.get("stats") or {}).items()
        if k.endswith("_number") and isinstance(v, int) and not isinstance(v, bool)
    }
    regions = [
        {
            "id": int(r.get("id") or 0),
            "parent": int(r.get("parent_id") or 0),
            "name": str(r.get("name") or ""),
            "explored": percent(r.get("exploration_percentage")),
            "areas": [
                {
                    "name": str(a.get("name") or ""),
                    "explored": percent(a.get("exploration_percentage")),
                }
                for a in r.get("area_exploration_list") or []
            ],
        }
        for r in data.get("world_explorations") or []
    ]
    fetched = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"fetched_at": fetched, "stats": stats, "regions": regions}


# --- Teams the player used (Battle Chronicle) ----------------------------------------------
#
# The in-game Party Setup isn't readable by any app, but the Battle Chronicle records the
# exact teams taken into each endgame mode. Field names as in genshin.py's models.

THEATER_KIND = {1: "own", 2: "trial", 3: "support"}  # genshin.py TheaterCharaType
TEAMS_HIDDEN = (
    "Turn on your Battle Chronicle in HoYoLAB (Battle Chronicle → Settings) to see the teams "
    "you used here."
)
TRAVELER_IDS = {"10000005", "10000007"}


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _who(a: dict[str, Any], id_key: str = "avatar_id") -> dict[str, Any]:
    return {"id": str(a.get(id_key) or a.get("id") or ""), "name": str(a.get("name") or "")}


def abyss_teams(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Every half of every chamber played this period: floor, chamber, half, stars, team."""
    teams = []
    for floor in raw.get("floors") or []:
        for chamber in floor.get("levels") or []:
            for battle in chamber.get("battles") or []:
                members = [_who(a, "id") for a in battle.get("avatars") or []]
                if members:
                    teams.append(
                        {
                            "floor": _int(floor.get("index")),
                            "chamber": _int(chamber.get("index")),
                            "half": _int(battle.get("index")),
                            "stars": _int(chamber.get("star")),
                            "members": members,
                        }
                    )
    if not teams:
        return None
    return {
        "start": _int(raw.get("start_time")),
        "end": _int(raw.get("end_time")),
        "max_floor": str(raw.get("max_floor") or ""),
        "stars": _int(raw.get("total_star")),
        "teams": teams,
    }


def theater_teams(raw: dict[str, Any]) -> dict[str, Any] | None:
    """The latest Imaginarium Theater run with details: each act's team (own, trial or a
    friend's support character)."""
    runs = [d for d in raw.get("data") or [] if d.get("has_data") and d.get("has_detail_data")]
    if not runs:
        return None
    run = max(runs, key=lambda d: _int((d.get("schedule") or {}).get("start_time")))
    acts = []
    for act in (run.get("detail") or {}).get("rounds_data") or []:
        members = [
            {**_who(a), "kind": THEATER_KIND.get(_int(a.get("avatar_type")), "own")}
            for a in act.get("avatars") or []
        ]
        if members:
            acts.append(
                {
                    "act": _int(act.get("round_id")),
                    "medal": bool(act.get("is_get_medal")),
                    "members": members,
                }
            )
    stat, schedule = run.get("stat") or {}, run.get("schedule") or {}
    return {
        "start": _int(schedule.get("start_time")),
        "end": _int(schedule.get("end_time")),
        "difficulty": _int(stat.get("difficulty_id")),
        "best_act": _int(stat.get("max_round_id")),
        "medals": _int(stat.get("medal_num")),
        "acts": acts,
    }


def onslaught_teams(raw: dict[str, Any]) -> dict[str, Any] | None:
    """The latest Stygian Onslaught season played alone: each boss fight's team and time."""
    seasons = [d for d in raw.get("data") or [] if (d.get("single") or {}).get("has_data")]
    if not seasons:
        return None
    season = max(seasons, key=lambda d: _int((d.get("schedule") or {}).get("start_time")))
    single, schedule = season["single"], season.get("schedule") or {}
    fights = []
    for fight in single.get("challenge") or []:
        members = [_who(a) for a in fight.get("teams") or []]
        if members:
            fights.append(
                {
                    "boss": str(
                        (fight.get("monster") or {}).get("name") or fight.get("name") or ""
                    ),
                    "seconds": _int(fight.get("second")),
                    "members": members,
                }
            )
    best = single.get("best") or {}
    return {
        "name": str(schedule.get("name") or ""),
        "start": _int(schedule.get("start_time")),
        "end": _int(schedule.get("end_time")),
        "difficulty": _int(best.get("difficulty")),
        "seconds": _int(best.get("second")),
        "fights": fights,
    }


async def fetch_played_teams(cookies: dict[str, str], uid: str) -> dict[str, Any]:
    """The teams the player took into Spiral Abyss (this period, or the last one if this one
    has no runs yet), Imaginarium Theater and Stygian Onslaught. Three or four read-only
    requests; each mode fails on its own. Never changes the player's privacy settings."""
    from datetime import UTC, datetime

    client = make_client(cookies)
    out: dict[str, Any] = {
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    }

    async def read(mode: str, endpoint: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        try:
            return await client._request_genshin_record(endpoint, int(uid), payload=payload)
        except genshin.errors.DataNotPublic:
            out[f"{mode}_error"] = TEAMS_HIDDEN
        except genshin.errors.GenshinException as exc:
            out[f"{mode}_error"] = friendly_error(exc).message
        return None

    raw = await read("abyss", "spiralAbyss", {"schedule_type": 1})
    abyss = abyss_teams(raw) if raw else None
    if raw is not None and abyss is None:  # a new period with no runs yet: the last one
        previous = await read("abyss", "spiralAbyss", {"schedule_type": 2})
        abyss = abyss_teams(previous) if previous else None
    out["abyss"] = abyss
    raw = await read("theater", "role_combat", {"need_detail": "true"})
    out["theater"] = theater_teams(raw) if raw else None
    raw = await read("onslaught", "hard_challenge", {"need_detail": "true"})
    out["onslaught"] = onslaught_teams(raw) if raw else None
    return out


# --- Transaction logs (primogems, Genesis Crystals, resin) ---------------------------------


# genshin.py still points at hk4e-api-os.hoyoverse.com (now 504s); the log moved here.
SELF_HELP_URL = {
    "global": "https://public-operation-hk4e-sg.hoyoverse.com/common/hk4e_self_help_query/User/",
}
LOG_ENDPOINT = {"primogem": "GetPrimogemLog", "crystal": "GetCrystalLog", "resin": "GetResinLog"}


async def fetch_currency_log(
    cookies: dict[str, str],
    uid: str,
    kind: str,
    known_ids: set[str],
    page_delay: float = 0.3,
    utc_offset_hours: float = 8,
) -> list[dict[str, Any]]:
    """New transaction-log entries for `kind`, newest first, stopping at a stored id.

    Uses a separate read-only authkey for the in-game transaction history ("csc").
    """
    import asyncio
    from datetime import UTC, datetime, timedelta

    import httpx

    try:
        authkey = await make_client(cookies).fetch_authkey(int(uid), auth_appid="csc")
    except genshin.errors.GenshinException as exc:
        raise friendly_error(exc) from None
    url = SELF_HELP_URL["global"] + LOG_ENDPOINT[kind]
    offset = timedelta(hours=utc_offset_hours)
    out: list[dict[str, Any]] = []
    end_id = "0"
    async with httpx.AsyncClient(timeout=25) as http:
        for _ in range(500):  # hard stop: 10,000 entries
            params = {
                "authkey_ver": "1",
                "sign_type": "2",
                "authkey": authkey,
                "lang": "en",
                "end_id": end_id,
                "size": "20",
            }
            try:
                resp = await http.get(url, params=params)
                body = resp.json()
            except (httpx.HTTPError, ValueError):
                raise SourceError(
                    "network", "Couldn't read your primogem log right now. Try again later."
                ) from None
            if body.get("retcode") != 0:
                raise SourceError(
                    "log_error", f"HoYoverse refused the primogem log ({body.get('retcode')})."
                )
            page = (body.get("data") or {}).get("list") or []
            for t in page:
                tid = str(t["id"])
                if tid in known_ids:
                    return out
                local = datetime.strptime(t["datetime"], "%Y-%m-%d %H:%M:%S")
                out.append(
                    {
                        "id": tid,
                        "time": (local - offset).replace(tzinfo=UTC),
                        "amount": int(str(t["add_num"]).replace("+", "")),
                        "reason": str(t.get("reason", "")),
                    }
                )
            if len(page) < 20:
                break
            end_id = str(page[-1]["id"])
            await asyncio.sleep(page_delay)
    return out
