# Paimon's Planner

A Genshin Impact planner for you and your friends. It answers three questions for your own
account: **what to pull, what to farm, and which teams to run**.

- **Banners:** pity, guarantee and Capturing Radiance on every banner, luck stats, and your
  exact odds of getting a character or weapon by a date.
- **Characters and artifacts:** build grades, the next upgrades worth doing, and who should
  wear which artifact.
- **Teams and endgame:** the best teams from your roster (today and once everyone is built),
  Spiral Abyss pairs and Imaginarium Theater line-ups.
- **Today:** resin, commissions and a "spend your resin" plan for today's open domains.
- **Map:** the map of Teyvat with every Shrine of Depths, chest and oculus (from HoYoverse's own
  HoYoLAB map). Tick off what you've done; linked accounts also see their Battle Chronicle
  exploration.

Link your HoYoverse account (email login, or the browser helper for Google/Apple/Facebook
accounts), look up your UID for a quick showcase, or import a wish link or UIGF file.

Fan-made, read-only, and not affiliated with HoYoverse.

## Use it

- **The friends' site** runs on a small cloud server: https://my-planner.duckdns.org.
  The owner manages it with `admin.cmd` (the Admin console) and ships updates with
  `deploy/server/upload.ps1`. See [HOSTING.md](HOSTING.md).
- **On your own PC:**
  1. Install [uv](https://docs.astral.sh/uv/) and [Node.js LTS](https://nodejs.org/). On Windows:
     `winget install astral-sh.uv OpenJS.NodeJS.LTS`
  2. Double-click **`start.cmd`**. It builds the site and opens http://localhost:8000.
     (`host.cmd` does the same and adds a temporary public link for friends.)

To look around without your own data, make a demo wish history with
`cd backend` and `uv run python scripts/make_demo.py`, then upload `backend/var/demo_uigf.json`
on the Import page (**Export file** tab).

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
| Frontend checks | `cd frontend && npm run check && npm test && npx prettier --check .` |
| Time the API on real data | `cd backend && uv run python scripts/bench.py --help` |
| Update game data (new patch) | automatic while the app runs (daily); by hand: `cd backend && uv run python scripts/update_gamedata.py` |
| Ship to the cloud server | commit, then `deploy\server\upload.ps1` (see HOSTING.md, Option 3) |
| Package the browser helper | `uv run --project backend python extension/tools/package.py` |

## How it works

- **Backend** (`backend/`): Python 3.12, FastAPI, SQLModel on SQLite. One process serves the
  owner's address and the public site (`app/serve.py`); which address a request arrives on
  decides who is the owner.
- **Pity engine** (`backend/app/pity/`): pure Python, no framework imports. Each banner's state
  is rebuilt from the stored wishes; unknowns stay "unknown" until the history resolves them.
  The planner is exact dynamic programming, checked against Monte Carlo in the tests.
- **Recommendations** (`backend/app/recommend/`): our own build checks, team scoring, endgame,
  artifact and resin planners, from game facts in `data/` (generated from open community
  sources and refreshed daily by the app) and our own character profiles. Guide sites are
  only linked, never copied.
- **Frontend** (`frontend/`): a SvelteKit single-page app with Tailwind CSS.
- **Secrets:** wish links are used once and never stored; HoYoverse logins are stored only
  encrypted; profile keys and admin passcodes only as hashes; passwords never.

