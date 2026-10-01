"""Routes: the owner's admin page. Only the owner's own address (local mode) may use them.

Everything here reads the shared database: who has a profile, linked accounts and their sync
state, problem reports, recent imports, and the database file itself.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlmodel import select

from app.api.deps import ModeDep, SessionDep, SettingsDep
from app.api.routes import APP_VERSION, public_url
from app.api.views import _utc_iso as utc  # stored times are UTC without a zone
from app.storage import repository as repo
from app.storage.models import Account, HoyolabLink, ImportRun, Profile, RosterSnapshot, WishRecord

router = APIRouter(prefix="/api/admin")
STARTED_AT = datetime.now().astimezone()


def owner_only(mode: ModeDep) -> None:
    if mode != "local":
        raise HTTPException(403, "Only on the planner's own computer.")


OwnerDep = Annotated[None, Depends(owner_only)]


@router.get("")
def overview(_: OwnerDep, request: Request, session: SessionDep, cfg: SettingsDep):
    profiles = session.exec(select(Profile)).all()
    links = {link.id: link for link in session.exec(select(HoyolabLink)).all()}
    wishes = dict(
        session.exec(
            select(WishRecord.account_id, func.count()).group_by(WishRecord.account_id)
        ).all()
    )
    sources: dict[int, list[str]] = {}
    for account_id, source in session.exec(
        select(RosterSnapshot.account_id, RosterSnapshot.source)
    ).all():
        sources.setdefault(account_id, []).append(source)

    accounts = []
    for a in session.exec(select(Account).order_by(Account.created_at)).all():
        link = links.get(a.link_id) if a.link_id else None
        accounts.append(
            {
                "uid": a.uid,
                "nickname": a.nickname,
                "adventure_rank": a.adventure_rank,
                "region": a.region,
                "yours": a.profile_id == repo.LOCAL_PROFILE_ID,
                "wishes": wishes.get(a.id, 0),
                "roster": sorted(sources.get(a.id, [])),
                "added_at": utc(a.created_at),
                "last_import_at": utc(a.last_import_at),
                "link": (
                    {
                        "method": link.method,
                        "last_sync_at": utc(link.last_sync_at),
                        "last_error": link.last_error,
                    }
                    if link
                    else None
                ),
            }
        )

    runs = session.exec(select(ImportRun).order_by(ImportRun.started_at.desc()).limit(25)).all()
    local = session.get(Profile, repo.LOCAL_PROFILE_ID)
    catalog = request.app.state.catalog
    return {
        "site": {
            "public_url": public_url(cfg),
            "app_version": APP_VERSION,
            "started_at": STARTED_AT,
            "game_data_date": catalog.data_date,
            "phone_link": bool(local and local.key_hash),
            "auto_sync_hours": cfg.auto_sync_hours,
        },
        "counts": {
            "profiles": sum(1 for p in profiles if p.id != repo.LOCAL_PROFILE_ID),
            "accounts": len(accounts),
            "linked": len(links),  # logins; one login can cover several game accounts
            "wishes": sum(wishes.values()),
        },
        "accounts": accounts,
        "runs": [
            {
                "source": r.source,
                "status": r.status,
                "added": r.added,
                "error": r.error_message,
                "started_at": utc(r.started_at),
                "yours": r.profile_id == repo.LOCAL_PROFILE_ID,
            }
            for r in runs
        ],
        "feedback": [
            {"at": utc(f.created_at), "page": f.page, "message": f.message, "contact": f.contact}
            for f in repo.recent_feedback(session, 50)
        ],
        "database": database_info(cfg.db_path),
    }


@router.post("/backup")
def backup_now(_: OwnerDep, cfg: SettingsDep):
    """A consistent copy of the database in var/backups (safe while the app runs)."""
    folder = cfg.db_path.parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{cfg.db_path.stem}-{datetime.now():%Y%m%d-%H%M%S}.db"
    with sqlite3.connect(cfg.db_path) as src, sqlite3.connect(dest) as out:
        src.backup(out)
    return {"file": dest.name, "bytes": dest.stat().st_size}


def database_info(path: Path) -> dict:
    """What the database is, where it lives, how big it is and what's in it."""

    def size(p: Path) -> int:
        return p.stat().st_size if p.exists() else 0

    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as con:
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                " ORDER BY name"
            )
        ]
        rows = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        journal = con.execute("PRAGMA journal_mode").fetchone()[0]
    backups = sorted((path.parent / "backups").glob("*.db"), reverse=True)
    return {
        "engine": f"SQLite {sqlite3.sqlite_version}",
        "path": str(path),
        "bytes": size(path) + size(Path(f"{path}-wal")),
        "journal": journal,
        "tables": [{"name": t, "rows": rows[t]} for t in tables],
        "backups": [
            {
                "file": b.name,
                "bytes": b.stat().st_size,
                "at": datetime.fromtimestamp(b.stat().st_mtime),
            }
            for b in backups[:10]
        ],
        "backups_dir": str(path.parent / "backups"),
    }
