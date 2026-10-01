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
    # People are shown by the username they chose, never by in-game names or UIDs.
    profiles = {p.id: p for p in session.exec(select(Profile)).all()}
    links = session.exec(select(HoyolabLink)).all()
    wishes = dict(
        session.exec(
            select(WishRecord.account_id, func.count()).group_by(WishRecord.account_id)
        ).all()
    )
    sources: dict[int, set[str]] = {}
    for account_id, source in session.exec(
        select(RosterSnapshot.account_id, RosterSnapshot.source)
    ).all():
        sources.setdefault(account_id, set()).add(source)

    def label(profile_id: str) -> str:
        """How a person is shown: the username they chose, never an in-game name. Everyone is
        asked for one at setup; until then a neutral tag from their (random) profile id."""
        p = profiles.get(profile_id)
        if p and p.username:
            return p.username
        if profile_id == repo.LOCAL_PROFILE_ID:
            return "You (admin)"
        return f"Visitor {profile_id[:4]}"

    people: dict[str, dict] = {}

    def person(profile_id: str) -> dict:
        if profile_id not in people:
            p = profiles.get(profile_id)
            people[profile_id] = {
                "name": label(profile_id),
                "named": bool(p and p.username),
                "yours": profile_id == repo.LOCAL_PROFILE_ID,
                "joined": utc(p.created_at) if p else None,
                "delete_after": utc(p.delete_after) if p else None,
                "game_accounts": 0,
                "wishes": 0,
                "data_from": set(),
                "logins": [],
            }
        return people[profile_id]

    for a in session.exec(select(Account).order_by(Account.created_at)).all():
        row = person(a.profile_id)
        row["game_accounts"] += 1
        row["wishes"] += wishes.get(a.id, 0)
        row["data_from"] |= sources.get(a.id, set())
    for link in links:
        person(link.profile_id)["logins"].append(
            {
                "method": link.method,
                "last_sync_at": utc(link.last_sync_at),
                "last_error": link.last_error,
            }
        )
    # Anyone who chose a name is listed even before adding data. The admin's own profile only
    # appears when it holds data (on a server it's just the console's identity).
    for p in profiles.values():
        if p.username and p.id != repo.LOCAL_PROFILE_ID:
            person(p.id)
    for row in people.values():
        row["data_from"] = sorted(row["data_from"])

    runs = session.exec(select(ImportRun).order_by(ImportRun.started_at.desc()).limit(25)).all()
    local = profiles.get(repo.LOCAL_PROFILE_ID)
    catalog = request.app.state.catalog
    friends = [pid for pid in profiles if pid != repo.LOCAL_PROFILE_ID]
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
            "people": sum(1 for pid in people if pid != repo.LOCAL_PROFILE_ID),
            "visitors_without_data": sum(1 for pid in friends if pid not in people),
            "game_accounts": sum(r["game_accounts"] for r in people.values()),
            "linked": len(links),
            "wishes": sum(wishes.values()),
        },
        "people": sorted(people.values(), key=lambda r: (not r["yours"], r["joined"] or "")),
        "runs": [
            {
                "who": label(r.profile_id),
                "source": r.source,
                "status": r.status,
                "added": r.added,
                "error": r.error_message,
                "started_at": utc(r.started_at),
            }
            for r in runs
        ],
        "feedback": [
            {
                "who": label(f.profile_id),
                "at": utc(f.created_at),
                "page": f.page,
                "message": f.message,
                "contact": f.contact,
            }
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
