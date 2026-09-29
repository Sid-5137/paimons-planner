"""Runs imports and records their progress. The wish URL only lives in this call's memory."""

from __future__ import annotations

import logging

from sqlalchemy import Engine
from sqlmodel import Session

from app.gamedata.catalog import Catalog
from app.gamedata.regions import region_for_uid
from app.sources.common import ImportedWish, SourceError
from app.sources.gacha_log import FetchProgress, GachaLogClient, WishUrl
from app.sources.uigf import parse_uigf
from app.storage import repository as repo
from app.storage.models import ImportRun, utcnow

log = logging.getLogger(__name__)


def _update_run(engine: Engine, run_id: str, **changes) -> None:
    with Session(engine) as s:
        run = s.get(ImportRun, run_id)
        if run is None:
            return
        for key, value in changes.items():
            setattr(run, key, value)
        s.add(run)
        s.commit()


async def import_wishes(
    engine: Engine,
    client: GachaLogClient,
    run_id: str,
    profile_id: str,
    url: WishUrl,
    source: str = "api",
    stage_prefix: str = "",
) -> tuple[str, int]:
    """Fetch new wishes for the link's account and store them. Returns (uid, added).

    Raises SourceError; progress goes to the ImportRun row.
    """
    state = {"account_id": None, "pages": 0, "fetched": 0, "added": 0}
    run = _read_run(engine, run_id)
    base_fetched, base_added = run.fetched, run.added

    def stop_ids(uid: str) -> set[str]:
        with Session(engine) as s:
            if state["account_id"] is None:
                account = repo.get_or_create_account(s, profile_id, uid, region_for_uid(uid))
                state["account_id"] = account.id
                _update_run(engine, run_id, account_id=account.id)
            return repo.known_ids(s, state["account_id"])

    def on_progress(p: FetchProgress) -> None:
        state["pages"] += 1
        _update_run(
            engine,
            run_id,
            stage=f"{stage_prefix}{p.label}, page {p.pages}",
            pages=state["pages"],
            fetched=base_fetched + state["fetched"] + p.fetched,
        )

    async def on_type_done(
        gacha_type: str, uid: str | None, region: str | None, wishes: list[ImportedWish]
    ) -> None:
        state["fetched"] += len(wishes)
        if not wishes or state["account_id"] is None:
            return
        with Session(engine) as s:
            state["added"] += repo.add_wishes(s, state["account_id"], wishes, source)
        _update_run(
            engine,
            run_id,
            fetched=base_fetched + state["fetched"],
            added=base_added + state["added"],
        )

    uid, _, _ = await client.fetch_all(url, stop_ids, on_progress, on_type_done)
    if uid is None:
        raise SourceError(
            "no_wishes", "The link worked, but this account has no wishes in the last year."
        )
    return uid, state["added"]


async def run_api_import(
    engine: Engine, client: GachaLogClient, run_id: str, profile_id: str, url: WishUrl
) -> None:
    async def job() -> None:
        await import_wishes(engine, client, run_id, profile_id, url)

    await run_job(engine, run_id, job)


async def run_job(engine: Engine, run_id: str, job) -> None:
    """Run an import job, recording success or a user-safe error on its ImportRun."""
    try:
        await job()
        _update_run(engine, run_id, status="done", stage="Done", finished_at=utcnow())
    except SourceError as exc:
        _update_run(
            engine,
            run_id,
            status="error",
            error_code=exc.code,
            error_message=exc.message,
            finished_at=utcnow(),
        )
    except Exception as exc:  # noqa: BLE001
        log.error("Import %s failed: %s", run_id, type(exc).__name__)
        _update_run(
            engine,
            run_id,
            status="error",
            error_code="internal",
            error_message="Something went wrong during the import. Please try again.",
            finished_at=utcnow(),
        )


def _read_run(engine: Engine, run_id: str) -> ImportRun:
    with Session(engine) as s:
        run = s.get(ImportRun, run_id)
        assert run is not None
        s.expunge(run)
        return run


def import_uigf_file(s: Session, profile_id: str, raw: bytes, catalog: Catalog) -> list[dict]:
    results = []
    for acc in parse_uigf(raw, catalog):
        account = repo.get_or_create_account(s, profile_id, acc.uid, region_for_uid(acc.uid))
        added = repo.add_wishes(s, account.id, acc.wishes, "uigf")
        results.append(
            {"uid": acc.uid, "records": len(acc.wishes), "added": added, "skipped": acc.skipped}
        )
    return results
