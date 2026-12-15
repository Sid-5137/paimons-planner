# Paimon's Planner

A planner for Genshin Impact players. It reads your own account and answers three questions:
**what to pull, what to farm, and which teams to run**, with the reasoning shown.

FastAPI and SQLite behind a SvelteKit app. It runs on your own PC, and it was also hosted on AWS
for a small group of friends from October to December 2026.

![Dashboard: today's resin, commissions and primogems, your team, and what to spend resin on](docs/screenshots/dashboard.webp)

## What it does

### Wishes: exact pity, exact odds

Pity, guarantee, Capturing Radiance and fate points for every banner, rebuilt from your wish
history. The planner works out the exact chance of getting a character or weapon by a date, and
whether pulling now costs you someone who's coming later.

| Pity on every banner | Your odds, pull by pull |
|---|---|
| ![Pity rings for the four banners](docs/screenshots/pity.webp) | ![Probability curve against number of pulls](docs/screenshots/odds.webp) |

![What to pull: a plain verdict, what's on the banners now and who's coming](docs/screenshots/what-to-pull.webp)

### Characters: what to fix next

Every build is graded S to D, with the upgrades worth doing first across the whole account, and
who should wear which artifact.

| Roster by role | One character's build check |
|---|---|
| ![Characters grouped by role with build grades](docs/screenshots/characters.webp) | ![Build check with a list of fixes](docs/screenshots/character.webp) |

### Teams and endgame

The best teams from the characters you own, why each one works, and single swaps that would
improve yours. The endgame planner splits your roster into two teams for Spiral Abyss and plans
Imaginarium Theater line-ups.

| Best teams | Two teams for Spiral Abyss |
|---|---|
| ![Ranked teams with reasons](docs/screenshots/teams.webp) | ![Team 1 with swaps and suggestions for Team 2](docs/screenshots/abyss-teams.webp) |

![Endgame: this Spiral Abyss period with a team for each half](docs/screenshots/endgame.webp)

### Map: only what's left

Every Shrine of Depths, chest, oculus and waypoint on HoYoverse's own HoYoLAB map. It hides the
regions your account has fully explored and lets you tick off the rest.

![The map of Teyvat with shrines and a panel of layers](docs/screenshots/map.webp)

### Admin console

For whoever runs the app: people, sync errors, problem reports, game-data updates and database
backups. Only the owner can open it, or someone they've made an admin.

| Overview | System |
|---|---|
| ![Counts, things that need attention and the latest activity](docs/screenshots/admin.webp) | ![Game data, database tables and backups](docs/screenshots/admin-system.webp) |

### Made for phones too

| | | |
|---|---|---|
| ![Dashboard on a phone](docs/screenshots/phone-dashboard.webp) | ![Teams on a phone](docs/screenshots/phone-teams.webp) | ![Map on a phone](docs/screenshots/phone-map.webp) |

## Install on a new PC (Windows)

1. Download the project: `git clone`, or **Code → Download ZIP** and unpack it.
2. Double-click **`setup.cmd`**. It installs [uv](https://docs.astral.sh/uv/),
   [Node.js](https://nodejs.org/) and [Git](https://git-scm.com/) if they're missing, then the
   app's own packages. uv brings its own Python 3.12.
3. Double-click **`start.cmd`**. It builds the website and opens http://localhost:8000. Close its
   window to stop the app.

Then link your HoYoverse account, look up a UID, or import a wish link or UIGF file. To look around
without an account, run `uv run python scripts/make_demo.py` in `backend`, then upload
`backend/var/demo_uigf.json` on the Import page (**Export file** tab).

**Moving to another PC:** your data is one file, `backend/var/planner.db`. Close the app and copy
it to the same place on the new PC, then link your HoYoverse account again there: saved logins are
encrypted with a key that stays on the old PC.

<details>
<summary><b>With pip instead of uv</b></summary>

You need Python 3.12, Node.js and Git.

```
cd frontend
npm ci
npm run build
cd ..\backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

</details>

<details>
<summary><b>On macOS or Linux</b></summary>

```
(cd frontend && npm ci && npm run build)
cd backend && uv run --no-dev uvicorn app.main:app --port 8000
```

Saved logins need a system keyring, or your own key in `PP_SECRET_KEY`.

</details>

## How it works

```
Browser (SvelteKit static app)
   │  JSON over /api
   ▼
FastAPI ── pity/       pure Python: rates, history → state, exact odds
        ├─ recommend/  pure Python: builds, teams, artifacts, endgame, resin
        ├─ sources/    one adapter per outside service
        ├─ services/   background jobs: imports, syncs, daily game data
        └─ storage/    SQLModel on SQLite
```

- **Exact probabilities, not simulations.** The planner is dynamic programming over pity,
  guarantee, Capturing Radiance and fate points. A Monte Carlo simulation exists only in the tests,
  to check it.
- **State is always derived.** Pity is recomputed from the stored wishes, never saved, so fixing a
  rule fixes every number. What the history can't prove stays "unknown" instead of guessed.
- **Its own recommendation engine.** Teams are scored on reactions, roles, energy, resonance and
  how well each character is built. Facts about each kit are read from the game's own text. The
  search for the best team is exact and is checked against a plain second implementation.
- **Data that keeps itself current.** The app checks for new game data once a day and swaps it in
  only after a complete, sane run.
- **Careful with secrets.** Passwords are never stored. Wish links are used once and dropped. Saved
  logins are encrypted, profile keys are stored as hashes, and a filter keeps all of them out of
  the logs.
- **One app, two modes.** The address a request arrives on decides whether it's the owner or a
  visitor with a private profile, so nothing a visitor sends can make them the owner.

**Built with:** Python 3.12, FastAPI, SQLModel, SQLite, NumPy · Svelte 5, SvelteKit, TypeScript,
Tailwind CSS, Leaflet · pytest, Hypothesis, respx, Vitest · Docker, Caddy.

## Develop

Run two terminals. The frontend dev server forwards `/api` to the backend.

```
cd backend && uv run fastapi dev app/main.py        # http://127.0.0.1:8000
cd frontend && npm run dev                          # http://localhost:5173
```

| Task | Command |
|---|---|
| Backend tests | `cd backend && uv run pytest` |
| Backend lint | `cd backend && uv run ruff check . && uv run ruff format --check .` |
| Frontend checks | `cd frontend && npm run check && npm test && npm run lint` |
| Time the API on real data | `cd backend && uv run python scripts/bench.py --help` |
| Update the game data in the repo | `cd backend && uv run python scripts/update_gamedata.py` |
| Package the browser helper | `uv run --project backend python extension/tools/package.py` |

| Folder | What's in it |
|---|---|
| `backend/` | The API, the pity engine, the recommendation engine and their tests |
| `frontend/` | The website |
| `data/` | Game facts (generated) and our own character profiles and rules |
| `extension/` | Chrome/Edge helper that links an account without typing a password |
| `docs/` | How each feature works, research notes with sources, design notes, what could come next |
| `deploy/`, `Dockerfile`, `fly.toml` | Hosting it for other people: see [HOSTING.md](HOSTING.md) |

How each feature works is in [docs/features.md](docs/features.md).

## Good to know

- Fan-made and not affiliated with HoYoverse. Genshin Impact, its characters and artwork are
  trademarks and © of HoYoverse.
- Read-only: it never does anything in the game and never gets around a captcha.
- The pity rules are community-researched, not official. Every number used has its source next to
  it in [`config.py`](backend/app/pity/config.py).
- Guide sites are only linked, never copied.
