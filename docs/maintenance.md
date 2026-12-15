# Maintenance

## When a new game version comes out (about every 6 weeks)

While the app runs it checks for new game data once a day and keeps its own copy in
`backend/var/gamedata/`. The copy in the repo's `data/` changes only when someone runs the generator:
`uv run python scripts/update_gamedata.py` in `backend/` (or `--only endgame`, `--only sets`), then
review the diff. Files that start with "# GENERATED" are never edited by hand.

- Run the generator. Fix a wrong or missing banner in `data/banner_patches.yaml`
- Update `data/standard_pool.yaml` (with dates) if the standard pool changed
- Re-check the pity rules. If a number changed, update `backend/app/pity/config.py` (with its source), the expected averages in `tests/test_model_planner.py`, and the tables in `docs/pity-and-sources.md` and `docs/research/pity-rules.md`
- Run a live import to catch API changes
- Add profiles for new characters (`data/profiles.yaml`); review the ones whose kits or best sets changed
- Check the team picks for new characters; their support values are in `data/party_rules.yaml`
- New region on the Map page: add its Shrine of Depths / oculus / chest category ids to `data/map.yaml` (HoYoLAB's ids; the number in their map links' `shown_types=`), and its HoYoLAB area id with its Battle Chronicle region names under `explored`
- New map on the Map page that shows a dark rectangle: add its map id and flat fill colour to `FILL_BY_MAP` in `frontend/src/lib/mapSea.ts`

## Risks
- Unofficial endpoints can change without notice. Mitigation: adapters, fixtures and clear error messages.
- Pity rules, especially Capturing Radiance, aren't officially published. Mitigation: everything is configurable and the assumptions are visible.
- People who only play on mobile can't easily get the wish link; linking an account avoids it.
- Game assets and trademarks: keep the fan-made disclaimer and use no official logos. The working name uses a HoYoverse character, so rename before any public launch.

## What the tests must keep covering

**Engine (history → state).** Hand-written sequences:
- 5★ at pull 78, lost 50/50 → pity 0, next 5★ guaranteed
- A guaranteed 5★ clears the guarantee
- A 5★ on the 10th pull since the last 4★ → the 4★ counter keeps counting and the next pull is a 4★
- A 10-pull with identical timestamps is ordered by `id`
- `301` and `400` records form one track
- Tighnari on the character banner before his standard-pool date is a win; after it, a loss
- History starting mid-pity → the first 5★'s outcome is `unknown`; later ones resolve
- Weapon fate points reset at the banner boundary; with no charted weapon set, fate status is `unknown`
- Pity above hard pity in the data is flagged as an anomaly

**Model (state → probabilities)**
- P(5★ by pull 90) = 1 on character/standard banners, and by pull 80 on the weapon banner. P(4★+ within 10) = 1
- Distributions sum to 1. Expected pulls per 5★ matches the community consolidated rate (~1.6%, about 62 pulls)
- The DP planner agrees with a seeded Monte Carlo within tolerance

**Import & storage**
- Overlapping imports don't duplicate wishes. Merging is idempotent and order-independent (Hypothesis)
- Pagination, stopping at a known `id`, throttling/backoff and an expired authkey are tested with mocked HTTP (respx) and sanitized fixtures
- UIGF export → import round-trips losslessly
- No log line or error message ever contains an authkey (test with a sentinel value)

**Teams:** the exact team search is checked against `tests/team_reference.py`, a plain second version of the search and the reaction rules. Change both when the procedure changes. The weight tables are shared, so a wrong weight isn't caught there.

**Frontend:** Vitest for the pure helpers in `src/lib`. There are no browser tests; check pages by hand at 390 px and 1280 px.
