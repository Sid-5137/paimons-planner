# Paimon's Planner

A Genshin Impact wish tracker and planner. It shows your pity, guarantee and Capturing Radiance state on every banner, and your exact odds of getting a character or weapon by the end of the banner.

Fan-made, read-only, and not affiliated with HoYoverse.

## Run it

1. Install [uv](https://docs.astral.sh/uv/) and [Node.js LTS](https://nodejs.org/). On Windows:
   `winget install astral-sh.uv OpenJS.NodeJS.LTS`
2. Double-click **`start.cmd`**. It builds the site and opens http://localhost:8000.
   To have friends use it too, double-click **`host.cmd`** instead: same app and data for
   you at http://localhost:8000, plus a public link for friends (see [HOSTING.md](HOSTING.md)).
3. Link your HoYoverse account (or import your wishes) and follow the steps.

To look around before importing your own wishes, load the demo history:

```
cd backend
uv run python scripts/make_demo.py
```

Then upload `backend/var/demo_uigf.json` on the Import page, under the **Export file** tab.

## Develop

Run two terminals. The frontend dev server forwards `/api` requests to the backend.

```
cd backend && uv run fastapi dev app/main.py        # http://127.0.0.1:8000
cd frontend && npm run dev                          # http://localhost:5173
```

| Task | Command |
|---|---|
| Backend tests | `cd backend && uv run pytest` |
| Backend lint | `cd backend && uv run ruff check . && uv run ruff format --check .` |
| Frontend type check | `cd frontend && npm run check` |
| Frontend tests | `cd frontend && npm test` |
| Put the site online for friends from this PC | double-click `host.cmd` (see [HOSTING.md](HOSTING.md)) |
| Read friends' problem reports | `cd backend && uv run python scripts/feedback.py` |
| Update game data (new patch) | automatic while the app runs (daily); by hand: `cd backend && uv run python scripts/update_gamedata.py` |

## How it works

- **Wish import:** a PowerShell script (`frontend/static/get-wish-url.ps1`) finds the wish-history link in the game's web cache. The backend uses it once to page through HoYoverse's `getGachaLog` API, then discards it. The link's authkey is never stored or logged.
- **Pity engine** (`backend/app/pity/`): pure Python with no framework imports. It rebuilds each banner's state from the stored wishes. Unknowns stay "unknown" until the history resolves them.
- **Planner:** exact dynamic programming over pity, guarantee, Radiance counter and fate points, checked against Monte Carlo in the tests.
- **Game data** (`data/`): generated from open community sources and pinned in the repo. See `docs/research/`.

