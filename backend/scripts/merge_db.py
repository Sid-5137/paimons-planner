"""Copy every profile from one planner database into another (used once, when the friends'
site stopped having its own database and moved into the owner's).

    uv run python scripts/merge_db.py var/hosted.db var/planner.db

Both files are backed up to var/backups/ first. Profiles already in the target are skipped,
so running it twice adds nothing. Stop the app before running it.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.storage.db import make_engine  # noqa: E402

# Tables keyed by account; the ones with their own numeric id get a new one in the target.
ACCOUNT_TABLES = (
    "wish",
    "bannertarget",
    "rostersnapshot",
    "accountstatus",
    "wishlistentry",
    "currencylog",
    "balanceanchor",
    "tracksetting",
)
OWN_ID = {"wishlistentry", "hoyolablink", "account", "feedback"}


def backup(path: Path, folder: Path, stamp: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{path.stem}-{stamp}.db"
    with sqlite3.connect(path) as src, sqlite3.connect(dest) as out:
        src.backup(out)
    return dest


def rows(con: sqlite3.Connection, table: str) -> list[dict]:
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute(f'SELECT * FROM "{table}"')]


def columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in con.execute(f'PRAGMA table_info("{table}")')}


def insert(con: sqlite3.Connection, table: str, row: dict, cols: set[str]) -> int:
    row = {k: v for k, v in row.items() if k in cols}
    if table in OWN_ID:
        row.pop("id", None)
    names = ", ".join(f'"{k}"' for k in row)
    marks = ", ".join("?" for _ in row)
    cur = con.execute(f'INSERT INTO "{table}" ({names}) VALUES ({marks})', list(row.values()))
    return cur.lastrowid


def merge(source: Path, target: Path) -> dict[str, int]:
    make_engine(target).dispose()  # bring the target's tables and columns up to date
    src, dst = sqlite3.connect(source), sqlite3.connect(target)
    counts: dict[str, int] = {}
    try:
        cols = {t: columns(dst, t) for t in ("profile", "hoyolablink", "account", "importrun")}
        cols.update({t: columns(dst, t) for t in (*ACCOUNT_TABLES, "feedback")})
        existing = {r[0] for r in dst.execute("SELECT id FROM profile")}
        new_profiles = [p for p in rows(src, "profile") if p["id"] not in existing]
        moving = {p["id"] for p in new_profiles}
        with dst:
            for p in new_profiles:
                insert(dst, "profile", p, cols["profile"])
            counts["profile"] = len(new_profiles)

            link_ids: dict[int, int] = {}
            for link in rows(src, "hoyolablink"):
                if link["profile_id"] in moving:
                    link_ids[link["id"]] = insert(dst, "hoyolablink", link, cols["hoyolablink"])
            counts["hoyolablink"] = len(link_ids)

            account_ids: dict[int, int] = {}
            for acc in rows(src, "account"):
                if acc["profile_id"] in moving:
                    acc["link_id"] = link_ids.get(acc["link_id"]) if acc["link_id"] else None
                    account_ids[acc["id"]] = insert(dst, "account", acc, cols["account"])
            counts["account"] = len(account_ids)

            for table in ACCOUNT_TABLES:
                n = 0
                for row in rows(src, table):
                    if row["account_id"] in account_ids:
                        row["account_id"] = account_ids[row["account_id"]]
                        insert(dst, table, row, cols[table])
                        n += 1
                counts[table] = n

            taken = {r[0] for r in dst.execute("SELECT id FROM importrun")}
            n = 0
            for run in rows(src, "importrun"):
                if run["profile_id"] in moving and run["id"] not in taken:
                    run["account_id"] = account_ids.get(run["account_id"])
                    insert(dst, "importrun", run, cols["importrun"])
                    n += 1
            counts["importrun"] = n

            n = 0
            for fb in rows(src, "feedback"):
                if fb["profile_id"] in moving:
                    insert(dst, "feedback", fb, cols["feedback"])
                    n += 1
            counts["feedback"] = n
    finally:
        src.close()
        dst.close()
    return counts


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    folder = target.parent / "backups"
    for path in (source, target):
        print(f"Backed up {path.name} to {backup(path, folder, stamp)}")
    for table, n in merge(source, target).items():
        print(f"  {table}: {n} copied")


if __name__ == "__main__":
    main()
