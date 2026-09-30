"""Print "report a problem" messages from a Paimon's Planner database.

Run from backend/:  uv run python scripts/feedback.py [path/to/db]   (default: var/hosted.db)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlmodel import Session  # noqa: E402

from app.storage import repository as repo  # noqa: E402
from app.storage.db import get_engine, init_engine  # noqa: E402


def main() -> int:
    db = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parents[1] / "var" / "hosted.db"
    if not db.exists():
        print(f"No database at {db}")
        return 1
    init_engine(db)
    with Session(get_engine()) as s:
        rows = repo.recent_feedback(s)
    if not rows:
        print("No feedback yet.")
    for f in rows:
        when = f.created_at.strftime("%Y-%m-%d %H:%M")
        print(f"[{when}] {f.page or '-'}  (profile {f.profile_id[:6]})")
        print(f"  {f.message}")
        if f.contact:
            print(f"  contact: {f.contact}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
