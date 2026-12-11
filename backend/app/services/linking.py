"""Linked HoYoverse accounts: store the link, then sync wishes and characters through it."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Coroutine
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Session

from app.gamedata.regions import REGION_LABEL, region_for_uid, utc_offset
from app.secret_box import SecretBox
from app.services.imports import _update_run, import_wishes, run_job
from app.sources import hoyolab
from app.sources.common import SourceError
from app.sources.gacha_log import GLOBAL_API, GachaLogClient, WishUrl
from app.storage import repository as repo
from app.storage.models import HoyolabLink, utc_iso, utcnow

log = logging.getLogger(__name__)

SYNC_SECONDS = 15 * 60  # one login's whole sync (a first one reads a year of wishes)
ON_DEMAND_SECONDS = 20  # while someone waits for a page


def require_box(box: SecretBox | None) -> SecretBox:
    if box is None:
        raise SourceError(
            "no_secure_storage",
            "This computer has no secure place to keep the login, so linking is disabled.",
        )
    return box


async def finish_link(
    engine: Engine,
    box: SecretBox,
    profile_id: str,
    method: str,
    cookies: dict[str, str],
    *,
    can_sign_in: bool = False,
) -> dict[str, Any]:
    """Link a HoYoverse login to a profile. With `can_sign_in` (a visitor on the public site),
    a brand-new profile whose HoYoverse account already has a planner here is signed in to
    that planner instead: the view then carries `signed_in_key`, a new key for this device."""
    accounts = await hoyolab.genshin_accounts(cookies)
    if not accounts:
        raise SourceError(
            "no_genshin",
            "This HoYoverse account has no Genshin Impact profile linked on HoYoLAB.",
        )
    hid = hoyolab.hoyolab_id(cookies)
    with Session(engine) as s:
        signed_in_key = None
        if can_sign_in and repo.profile_is_empty(s, profile_id):
            uids = [a["uid"] for a in accounts]
            earlier = repo.profile_with_login(s, hid, uids, other_than=profile_id)
            if earlier is not None:  # logged out before, or another device: welcome back
                profile_id = earlier.id
                signed_in_key = repo.add_profile_key(s, profile_id)
        link = repo.upsert_link(s, profile_id, hid, method, box.seal(cookies))
        for a in accounts:
            account = repo.get_or_create_account(s, profile_id, a["uid"], region_for_uid(a["uid"]))
            account.link_id, account.nickname, account.adventure_rank = (
                link.id,
                a["nickname"],
                a["level"],
            )
            s.add(account)
        s.commit()
        view = link_view(s, link, cookies)
        if signed_in_key:
            view["signed_in_key"] = signed_in_key
        return view


def link_view(s: Session, link: HoyolabLink, cookies: dict[str, str] | None) -> dict[str, Any]:
    hid = link.hoyolab_id
    return {
        "id": link.id,
        "method": link.method,
        "hoyolab_id": f"{hid[:2]}•••{hid[-2:]}" if len(hid) > 4 else "•••",
        "created_at": utc_iso(link.created_at),
        "last_sync_at": utc_iso(link.last_sync_at),
        "last_error": link.last_error,
        "can_fetch_wishes": hoyolab.can_fetch_wishes(cookies) if cookies else None,
        "can_fetch_roster": hoyolab.can_fetch_roster(cookies) if cookies else None,
        "accounts": [
            {
                "uid": a.uid,
                "nickname": a.nickname,
                "adventure_rank": a.adventure_rank,
                "region_label": REGION_LABEL.get(a.region or "", "Unknown"),
            }
            for a in repo.link_accounts(s, link.id)
        ],
    }


async def run_link_sync(
    engine: Engine,
    gacha_client: GachaLogClient,
    box: SecretBox,
    run_id: str,
    profile_id: str,
    link_id: int,
    busy: set[int] | None = None,
) -> None:
    problems: list[SourceError] = []
    done_anything = False

    async def steps() -> None:
        nonlocal done_anything
        with Session(engine) as s:
            link = repo.get_link(s, profile_id, link_id)
            if link is None:
                raise SourceError("no_link", "That HoYoverse link no longer exists.")
            try:
                cookies = box.open(link.cookies_encrypted)
            except ValueError as exc:
                raise SourceError("link_expired", str(exc)) from None
            targets = [(a.uid, a.region) for a in repo.link_accounts(s, link.id)]

        state = {"cookies": cookies}

        async def save(new_cookies: dict[str, str]) -> None:
            state["cookies"] = dict(new_cookies)
            with Session(engine) as s:
                repo.update_link_cookies(s, link_id, box.seal(state["cookies"]))

        for uid, region in targets:
            if hoyolab.can_fetch_wishes(state["cookies"]):
                _update_run(engine, run_id, stage=f"UID {uid}: getting wish access")
                try:
                    authkey, fresh = await hoyolab.wish_authkey(state["cookies"], uid, save)
                    if fresh != state["cookies"]:
                        await save(fresh)
                    url = WishUrl(
                        api=GLOBAL_API,
                        params={
                            "authkey": authkey,
                            "authkey_ver": "1",
                            "sign_type": "2",
                            "auth_appid": "webview_gacha",
                            "game_biz": "hk4e_global",
                            "region": region or "",
                        },
                        game_biz="hk4e_global",
                    )
                    await import_wishes(
                        engine,
                        gacha_client,
                        run_id,
                        profile_id,
                        url,
                        source="hoyolab",
                        stage_prefix=f"UID {uid}: ",
                    )
                    done_anything = True
                except SourceError as exc:
                    if exc.code != "no_wishes":
                        problems.append(exc)
                    if exc.code == "link_expired":
                        break
                except Exception as exc:  # noqa: BLE001  (the other steps can still work)
                    problems.append(_unexpected("Wish sync", exc))

            if hoyolab.can_fetch_roster(state["cookies"]):
                _update_run(engine, run_id, stage=f"UID {uid}: reading your characters")
                try:
                    roster = await _roster_with_refresh(state["cookies"], uid, save)
                    with Session(engine) as s:
                        account = repo.get_account(s, profile_id, uid)
                        if account is not None:
                            repo.save_roster(s, account.id, "hoyolab", json.dumps(roster))
                    done_anything = True
                except SourceError as exc:
                    problems.append(exc)
                except Exception as exc:  # noqa: BLE001  (the other steps can still work)
                    problems.append(_unexpected("Character sync", exc))

            if hoyolab.can_fetch_roster(state["cookies"]):
                _update_run(engine, run_id, stage=f"UID {uid}: reading resin and income")
                await _save_status(engine, profile_id, uid, state["cookies"])
                _update_run(engine, run_id, stage=f"UID {uid}: reading your exploration")
                await _save_progress(engine, profile_id, uid, state["cookies"])
                _update_run(engine, run_id, stage=f"UID {uid}: reading your endgame teams")
                await _save_played(engine, profile_id, uid, state["cookies"])
            if hoyolab.can_fetch_wishes(state["cookies"]):
                _update_run(engine, run_id, stage=f"UID {uid}: reading your primogem log")
                await sync_currency_logs(engine, profile_id, uid, state["cookies"])

        await _refresh_accounts(engine, profile_id, link_id, state["cookies"])

    async def job() -> None:
        try:
            async with asyncio.timeout(SYNC_SECONDS):
                await steps()
        except SourceError as exc:
            problems.append(exc)
        except Exception as exc:  # noqa: BLE001
            problems.append(_unexpected("Sync", exc))
        # Whatever happened, it's this link's turn again in a few hours, not at once.
        with Session(engine) as s:
            link = s.get(HoyolabLink, link_id)
            if link is not None:
                link.last_sync_at = utcnow()
                link.last_error = problems[0].message if problems else None
                s.add(link)
                s.commit()
        if problems and not done_anything:
            raise problems[0]
        if problems:
            _update_run(
                engine, run_id, error_code=problems[0].code, error_message=problems[0].message
            )

    if busy is not None:
        if link_id in busy:
            _update_run(engine, run_id, status="done", stage="Already syncing")
            return
        busy.add(link_id)
    try:
        await run_job(engine, run_id, job)
    finally:
        if busy is not None:
            busy.discard(link_id)


def _unexpected(what: str, exc: Exception) -> SourceError:
    log.warning("%s failed: %s", what, type(exc).__name__)
    return SourceError(
        "sync_failed", "HoYoLAB didn't answer as expected. We'll try again in a few hours."
    )


async def _refresh_accounts(
    engine: Engine, profile_id: str, link_id: int, cookies: dict[str, str]
) -> None:
    """Adventure Rank and nickname change as the player plays; linking read them only once.
    One light request per sync (the account list linking uses)."""
    try:
        accounts = await hoyolab.genshin_accounts(cookies)
    except Exception as exc:  # noqa: BLE001  (a bonus; never fail a sync on it)
        log.warning("Account list fetch failed: %s", type(exc).__name__)
        return
    with Session(engine) as s:
        for a in accounts:
            account = repo.get_account(s, profile_id, a["uid"])
            if account is None or account.link_id != link_id:
                continue
            account.nickname = a["nickname"] or account.nickname
            account.adventure_rank = a["level"] or account.adventure_rank
            s.add(account)
        s.commit()


async def _in_time(what: str, fetch: Coroutine[Any, Any, None]) -> None:
    """Someone's page is waiting for this: if HoYoLAB is slow, they get the saved copy."""
    try:
        async with asyncio.timeout(ON_DEMAND_SECONDS):
            await fetch
    except TimeoutError:
        log.warning("%s refresh took too long", what)


async def _save_status(engine: Engine, profile_id: str, uid: str, cookies: dict[str, str]) -> None:
    try:
        status = await hoyolab.fetch_status(cookies, uid)
    except Exception as exc:  # noqa: BLE001  (status is a bonus; never fail a sync on it)
        log.warning("Status fetch failed: %s", type(exc).__name__)
        return
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        if account is not None:
            repo.save_status(s, account.id, json.dumps(status))


async def _save_progress(
    engine: Engine, profile_id: str, uid: str, cookies: dict[str, str]
) -> None:
    """Exploration for the Map page. A hidden Battle Chronicle is saved as its message, so the
    page can say what to switch on instead of asking HoYoLAB again on every visit. Any other
    failure keeps what we had."""
    keep = False
    try:
        progress = await hoyolab.fetch_progress(cookies, uid)
    except SourceError as exc:
        progress = {"fetched_at": utc_iso(utcnow()), "error": exc.message}
        keep = exc.code != "hidden"
    except Exception as exc:  # noqa: BLE001  (a bonus; never fail a sync on it)
        log.warning("Exploration fetch failed: %s", type(exc).__name__)
        return
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        if account is None:
            return
        old = repo.get_progress(s, account.id) if keep else None
        repo.save_progress(s, account.id, old.data if old else json.dumps(progress))


async def refresh_progress(engine: Engine, box: SecretBox, profile_id: str, uid: str) -> None:
    """On-demand exploration refresh for a linked UID (the Map page, when it's out of date)."""
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        link = s.get(HoyolabLink, account.link_id) if account and account.link_id else None
        if link is None:
            return
        try:
            cookies = box.open(link.cookies_encrypted)
        except ValueError:
            return
    await _in_time("Exploration", _save_progress(engine, profile_id, uid, cookies))


async def _save_played(engine: Engine, profile_id: str, uid: str, cookies: dict[str, str]) -> None:
    """The teams used in Abyss, Theater and Onslaught (the Teams page rates them)."""
    try:
        played = await hoyolab.fetch_played_teams(cookies, uid)
    except Exception as exc:  # noqa: BLE001  (a bonus; never fail a sync on it)
        log.warning("Played-teams fetch failed: %s", type(exc).__name__)
        return
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        if account is None:
            return
        # A mode that couldn't be read this time keeps its last answer.
        old = repo.get_played(s, account.id)
        for mode, value in (json.loads(old.data) if old else {}).items():
            error = played.get(f"{mode}_error")
            if value and error and error != hoyolab.TEAMS_HIDDEN:
                played[mode] = value
                del played[f"{mode}_error"]
        repo.save_played(s, account.id, json.dumps(played))


async def refresh_played(engine: Engine, box: SecretBox, profile_id: str, uid: str) -> None:
    """On-demand refresh for a linked UID (the Teams page, when the saved copy is old)."""
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        link = s.get(HoyolabLink, account.link_id) if account and account.link_id else None
        if link is None:
            return
        try:
            cookies = box.open(link.cookies_encrypted)
        except ValueError:
            return
    await _in_time("Endgame teams", _save_played(engine, profile_id, uid, cookies))


async def sync_currency_logs(
    engine: Engine, profile_id: str, uid: str, cookies: dict[str, str]
) -> None:
    """Fetch new primogem and Genesis Crystal log entries. Never fails a sync."""
    for kind in ("primogem", "crystal"):
        with Session(engine) as s:
            account = repo.get_account(s, profile_id, uid)
            if account is None:
                return
            known = repo.currency_log_ids(s, account.id, kind)
            offset = utc_offset(account.region)
        try:
            entries = await hoyolab.fetch_currency_log(
                cookies, uid, kind, known, utc_offset_hours=offset
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("Currency log (%s) failed: %s", kind, type(exc).__name__)
            continue
        with Session(engine) as s:
            repo.add_currency_log(s, account.id, kind, entries)


async def refresh_status(engine: Engine, box: SecretBox, profile_id: str, uid: str) -> None:
    """On-demand status refresh for a linked UID (resin changes by the minute)."""
    with Session(engine) as s:
        account = repo.get_account(s, profile_id, uid)
        link = s.get(HoyolabLink, account.link_id) if account and account.link_id else None
        if link is None:
            return
        try:
            cookies = box.open(link.cookies_encrypted)
        except ValueError:
            return
    await _in_time("Status", _save_status(engine, profile_id, uid, cookies))


async def _roster_with_refresh(cookies: dict[str, str], uid: str, save) -> list[dict[str, Any]]:
    try:
        return await hoyolab.fetch_roster(cookies, uid)
    except SourceError as exc:
        if exc.code != "bad_cookies" or not cookies.get("stoken"):
            raise
    fresh = await hoyolab.refresh_tokens(cookies)
    await save(fresh)
    return await hoyolab.fetch_roster(fresh, uid)
