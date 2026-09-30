"""Regenerate the repo's data/ files from upstream (see app/gamedata/generate.py).

Run from backend/:  uv run python scripts/update_gamedata.py [--only endgame|sets]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.gamedata.generate import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
