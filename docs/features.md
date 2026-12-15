# How each feature works

Everything here is built and working. Each section names the files and API routes behind it, and the
reasons for the less obvious choices. Pity rules and data sources are in
[pity-and-sources.md](pity-and-sources.md); the look is in [look-and-feel.md](look-and-feel.md).

## Account linking

- `/link` supports password login (with Geetest v3/v4 and email-code steps) and a cookie fallback.
- **Email-code limits:** HoYoverse blocks accounts that get many verification emails, and every request past its limit lengthens the block. Per login name (an HMAC of its hash, `LoginGuard` table, key in `<db folder>/login-guard.key`; survives restarts and deploys): a code from the last 15 min is reused from any browser and no new one is asked for meanwhile; at most 3 codes a day; 12 h without asking after HoYoverse says "too many". A mistyped code keeps the same code box (no new email); "Email me a new code" goes through the same limits. A full password login is 4–8 HoYoverse requests and at most one email; syncs never send codes.
- One-click sync of wishes and characters.
- `/u/[uid]/characters` shows the roster with crit values.
- New accounts are auto-detected as having complete history.
- A browser helper (`extension/`) links Google/Apple/Facebook accounts without a password.

## Auto-sync and live status

- Linked accounts re-sync every `PP_AUTO_SYNC_HOURS` (default 6) while the app runs.
- A dashboard "Today" card shows resin, commissions, weekly bosses, realm currency, expeditions and primogems earned this month.
- The planner defaults to free-to-play income (the owner's choice, 2026-11-10: recent averages are inflated by events); "Your average" is one tap away. It remembers the typed balance, adding primogems earned since from the diary.
- HoYoLAB doesn't expose the current primogem or fate balance.
- `get_genshin_notes(autoauth=False)`: never flip the user's HoYoLAB privacy switches.

## Primogem balance from the transaction log

- A `csc` authkey (via `fetch_authkey(auth_appid="csc")`) reads the in-game primogem and Genesis Crystal logs.
- The log moved to `public-operation-hk4e-sg.hoyoverse.com/common/hk4e_self_help_query/User/Get{Primogem,Crystal}Log`. genshin.py's `hk4e-api-os` route now returns 504, so we call the new host ourselves in `sources/hoyolab.fetch_currency_log`.
- Balance: if the log reaches the account's start (new accounts), it's the sum of all entries. Otherwise the player saves a balance once and later entries are added to it.
- Planner edits are for "what if" only and never overwrite the balance.

## Build check

- `recommend/build.py` grades each character S–D.
- It checks level vs the AR cap, weapon lag, key talents, empty or low artifacts, main stats vs profile, set bonus, ER target and crit balance.
- It ranks "next upgrades" across the account.
- Profiles: curated in `data/profiles.yaml` (user roster plus popular characters), or derived from kit facts (`items.yaml → kit`: scaling stat from talent text, burst cost, heals/shields, ascension stat).

## Team engine

The basics; the reaction rules are in the next section.

- Team facts are extracted from each kit's text into `items.yaml → kit.team`: Moonsign providers and Ascendant Gleam needs, Nightsoul, Lunar and Stellar reaction enablers and needs, and Hexerei. Hand rules and support values live in `data/party_rules.yaml`.
- `recommend/teams.py` scores 4-character teams (strength, roles, sustain, reactions, resonance, region rules) with readable pros and cons.
- It also computes the best teams, a what-if for one or two characters, and ranked 5★ additions plus current-banner fit.
- The Teams page shows all of this; the API is under `/api/accounts/{uid}/teams`.
- Character strength (`build.investment`, 2026-09-30) counts everything: level 40%, weapon (level × rarity × refinement) 15%, key talents 12%, artifacts (rarity × level) 23%, build quality 10%, plus constellations and a small 5★-kit edge (the Traveler counts as 4★). Team scores weigh every member (carry 34, others 24), resonances by value (Pyro 4 … Anemo 1), and basic kit needs (something to swirl, a healer) only cost points when unmet. Under-built members are called out.
- "If everyone were built": best teams with every owned character at `build.potential` for the AR level cap, plus who to build first. Characters you don't own are also valued at that potential.
- "Team from your characters" (2026-09-30): the roster with levels and build grades. It starts with everyone levelled and geared (`ready`), has presets (Built, Lv 60+, Lv 70+, Everyone) and an optional "build around" character. It gives the best 3 teams from only the picked characters (`/teams/custom`; `best_teams(must=...)`), and the browser remembers the pick.

## Reactions v2 and teams you played

- Reaction weights from researched mechanics (`docs/research/reactions.md`):
  - **Lunar and Stellar:** Lunar-Charged 9, Stellar-Conduct 9, Stellar Swirl 8.5 (raised 2026-10-12 on 7.1 usage and KQM evidence), Lunar-Bloom and Lunar-Crystallize 7. With a Lunar/Stellar headline, Pyro and Geo resonance count half (`SPECIAL_HALF_RESONANCE`).
  - **Classic reactions:** Vaporize, Melt and Hyperbloom 7, Spread 6.5, Aggravate 6, Freeze, Bloom and Swirl 5, down to Crystallize 2.
- **How a team's reactions score** (`BASE_REACTIONS`, `SPECIAL_REACTIONS`, `_reaction_values` in `recommend/teams.py`):
  - **Replacement:** converters replace their base reaction (Lunar-Charged replaces Electro-Charged, Stellar-Conduct replaces Superconduct, Lunar-Bloom replaces Bloom, Hyperbloom and Burgeon).
  - **Main damage dealer:** a reaction counts fully only through the main damage dealer. Otherwise an amplifying or additive one counts at 65% and a Lunar or Stellar one at 80%.
  - **Contributors:** three or more characters adding to Lunar-Charged or Stellar Swirl add 0.5 weight.
  - **Swirl** is never the headline reaction when the team makes another one.
  - **Points:** the headline reaction in full plus a quarter of the best other reaction that *helps* it (Swirl/Crystallize, the Quicken family, Freeze with Stellar Swirl), at 1.6 points per weight. A reaction that shares the headline's element competes with it and adds nothing (2026-10-21: teams do more built around one reaction; Stellar-Conduct and Stellar Swirl compete for Cryo).
  - **Exact search:** the search is still exact, checked against `tests/team_reference.py`, which re-implements these rules plainly.
- **Best team for each reaction** (`best_by_reaction`): an exact bounded search per reaction that keeps only teams whose headline reaction matches (checked by brute force). It's on the Teams page as reaction chips sorted by score.
- **Traveler:** the Traveler isn't in the generated data. `data/traveler.yaml` holds kit facts per element, read by `Catalog.kit_for`. Cryo Traveler converts both Stellar reactions.
- **Teams you played** (`hoyolab.fetch_played_teams`, `services/played.py`, `GET /api/accounts/{uid}/teams/played`):
  - **What it reads:** the Battle Chronicle's teams from Spiral Abyss (every chamber half; the last period if this one has no runs yet), the latest Imaginarium Theater acts (own, trial or support) and Stygian Onslaught fights.
  - **Cost:** 3–4 read-only requests during syncs, and when the saved copy is older than 6 h. Privacy settings are never changed.
  - **Rating:** each team is rated (score plus an S–D grade) with the best single swap from your roster (`best_swaps`). Abyss swaps never take the other half's characters. The deepest chamber's two halves are compared with the strongest pair your roster can make. Theater has no swaps.
- **Rate any team:** `GET /api/accounts/{uid}/teams/rate?names=…` (unowned characters count as built).
- **Engine v3 (2026-10-21; `docs/research/reactions.md` → "Team engine v3 rules"):** element interference with the headline reaction (`INTERFERES`, −15% per element, ×0.6 when it's the carry's own element), carry reactions need an off-field source of the other element (`Member.off_field`), 80+ Energy bursts need a battery or same-element teammate (`Member.burst_cost`, `battery`), and EM sharers (`kit.roles.em_buffer`, generator v5) add points to EM-only reactions. Guides were read to check the engine's picks, never copied.
- **Best by reaction** (2026-10-21; `GET /api/accounts/{uid}/teams/focus?reaction=`, `ReactionFocus.svelte` on the Teams page's Best tab; it started as a Stellar-only section): pick any reaction your characters make (chips from `by_reaction`, which carries each reaction's `key`) and see your best teams built around it (`focused_teams`: the headline is that reaction and nobody brings a competing element), what each member does there (`team_jobs`), your current team if it's one of them, and the not-yet-built characters made for the reaction (converters, `wants_reactions`) ranked by how much they'd lift your best team. Support values for the Stellar characters (Odette 9, Vodyanitsa 7, Alyosha 6, Sandrone/Vesna 4) are set from public evidence in `data/party_rules.yaml`; other 6.x/7.x characters still get the default 3.
- **Team must have** (2026-10-21): the "Team from your characters" builder can require a Healer, Shielder, Buffer and/or Battery (`needs=` on `/teams/custom`; `teams_with_roles` scores every team of the pick and keeps those with each role, from `Member.tags`).
- **Best teams with one character** (`GET /api/accounts/{uid}/teams/with/{name}`, `TeamsWith.svelte` in each card's details on the Characters page): the 3 best teams from your characters that include them, and their role there (`main_damage_dealer`).
- **Your team now** (`CurrentTeam` table, `GET/PUT/DELETE /api/accounts/{uid}/teams/current`, `CurrentTeam.svelte`): HoYoLAB doesn't expose the in-game party, so the player taps their 4 owned characters once; it's rated with the best swaps. The Battle Chronicle section is labelled "Teams from your endgame runs".
- **Team 2 for Spiral Abyss** (2026-12-13; `SecondTeam` table, `GET/PUT/DELETE /api/accounts/{uid}/teams/second` in `api/team_two.py`, `SecondTeam.svelte`): "Your team now" is Team 1 (first half); Team 2 (second half) never shares a character with it: each picker greys out the other team's characters (`TeamPicker.svelte`), both PUT routes refuse a shared one, and each team's swaps never take the other's characters. Before Team 2 is set it suggests the 3 best teams from the built characters Team 1 leaves, ranked for this Abyss period's floor 12 second half (`recommend/endgame.second_team_options`: team score + the half's fit bonus); once set, a stronger one if there is. Fewer than 8 built characters: it says how many more.

## Character roles

Every character has a main role, **Main DPS**, **Sub-DPS** or **Support**, plus the other roles their kit supports (`also`: Mizuki is a Sub-DPS who can also be the Main DPS or a Support), tags (Healer, Shielder, Buffer, Debuffer, Battery, Converter, Off-field) and plain-language reasons. No weapon type is read anywhere; claymore users are often Main DPS only because their kits carry self-infusions.

- **Signals:** the generator (`GENERATOR_VERSION` in `generate.py`) reads them from each kit's own text into `items.yaml → kit.roles` (`generate.role_facts`):
  - on the field: a self-infusion (not party-wide ones, stat swaps or auras), a stance, a kit built around their own attacks, a state that "ends when <they> leave the field" (`on_field`);
  - off the field: coordinated attacks, damage at intervals, a summon that follows, damage when teammates act, effects that work "even when off-field" (`keeps_working`);
  - for the team: party buffs, RES/DEF shred, party Energy.
- **Other roles** (`roles._also`): on-field signals make a Sub-DPS/Support a possible Main DPS (`on_field` counts only here, and only with another on-field signal: supports have on-field states too); off-field damage makes a Main DPS a possible Sub-DPS; heals, shields, buffs or Energy make a Sub-DPS a possible Support (a Main DPS needs two kinds, e.g. Raiden). `also` in `data/roles.yaml` / `data/traveler.yaml` replaces the guess (Cryo Traveler: also Main DPS; Faruzan, Xianyun, Xilonen: none).
- **Classifier:** `recommend/roles.py` (`classify`) turns the signals into a role. Curated profiles and `data/roles.yaml` (ours; kit text misleads for e.g. Faruzan, Xilonen, Chiori, Klee) override the role, and the kit still adds tags. A Main DPS's heal or shield isn't a Healer/Shielder tag, since it's nearly always self-sustain (Hu Tao).
- **Where it's used:** `Catalog.role_for(name, element)`; a derived profile's role comes from it. The team engine's main damage dealer (`_carry`) is the strongest Main DPS, else the strongest member who can also play Main DPS (`Member.also`), else the strongest Sub-DPS, else the strongest member.
- **Characters page:** a Roles section with three groups (main role first, then "also"; top 5, "Show all"; tap to open that character), a role filter (counts "also"), role, "also …" and tag badges on each card, and "Why Main DPS/Sub-DPS/Support" in the details. The API adds `role` to each character in `/api/accounts/{uid}/characters`.

## Endgame planner

- `data/endgame.yaml` (generated; `update_gamedata.py --only endgame`) holds the current, previous and announced Spiral Abyss periods (blessing, floor 9-12 disorders, floor 12 enemies per half), Imaginarium Theater seasons (elements, Opening Characters, Special Guest Stars) and Stygian Onslaught. `data/endgame_rules.yaml` is hand-maintained (Theater difficulties: acts, characters needed, level).
- `recommend/endgame.py`: disorder text → boosted reactions/elements; Abyss = two disjoint teams maximising the weaker half, with a fit bonus per half; Theater = who can enter each difficulty (Opening Characters count as trials, owned guests count), who to level next, and three teams sharing no one.
- `/api/accounts/{uid}/endgame`, and the Endgame page (tabs for the three modes; this period and the next).

## Resin plan

- `data/farming.yaml` (generated) maps talent-book and weapon-material series to region and weekdays; `items.yaml` gives each character's talent book, boss and weekly-boss drops, and each weapon's material series.
- `recommend/farming.py` turns each character's needs (ascension boss drops at a level cap, talents below the ascension cap, weekly drops for talents 7+, a lagging weapon, artifact gaps from the build check, EXP) into tasks weighted by how much the character matters (in your best teams > in the "once built" teams > other built). Today's runs are fitted to current resin (the last synced amount plus the refill since); closed domains go to "coming up".
- `/api/accounts/{uid}/farming`, shown as "Spend your resin" on the dashboard.

## Artifacts

- `recommend/artifacts.py`: each substat measured in max-5★ rolls, weighted for the wearer (their profile's scaling stat, crit, Energy Recharge need); pieces below max level get a projection. Grades rate roll quality against the piece's own rarity, and Sands/Goblet/Circlet must have a wanted main stat.
- "Who should wear what" (`optimize`): starting from what everyone wears, one move at a time (a spare piece, or a slot swap between characters) and only when the account gains overall. Characters in your best teams weigh more; wrong-main-stat pieces are never suggested; moves under 1 roll are ignored.
- GOOD import (`sources/good.py`, `POST /api/accounts/{uid}/good`): the whole inventory from scanners such as Inventory Kamera, stored as roster source "good". With it, the plan uses every piece and spare pieces get keep / level / fodder verdicts. `data/artifact_sets.yaml` (generated) names sets and gives their icons and bonuses.
- The Characters tab has Builds and Artifacts sub-tabs (`/u/[uid]/artifacts`).

## Artifact sets for characters without a curated profile

`recommend/sets.py` scores every obtainable 5★ set (id ≥ 14000, 2+4 piece; `data/artifact_rules.yaml` lists unobtainable/situational ones) from its bonus text against the character: element 2-piece, scaling stat, healer/shielder, party buffs for supports, Energy Recharge and burst sets for big bursts, Anemo swirl, and the kit's own mechanics (a set naming the character's Lunar reaction or generic Lunar/Moonsign, Nightsoul, Stellar, Hexerei). Mechanic sets without the mechanic, other-element 4-pieces, physical sets and weapon-limited sets lose points. `Catalog.profile_for` fills derived profiles' `sets` this way (cached); curated profiles win. On the 28 curated profiles, 20 primary picks match. YAML now loads with libyaml's C loader (about 9x faster).

## Hosting for other people (not running now)

See `HOSTING.md`.

- **One app for owner and friends:** `app/serve.py` runs the app once with two addresses on one database (`backend/var/planner.db`): the owner's 127.0.0.1:8000 (local mode, no key) and the friends' 127.0.0.1:8001 (hosted mode). The address a request arrives on decides its mode (`scope["pp_mode"]`, read by `ModeDep` in `api/deps.py` / `settings.request_mode`); headers can't make a visitor the owner. `host.cmd` / `host.ps1` starts this, points a Cloudflare quick tunnel at 8001, writes the link to `backend/var/public-url.txt` (shown on the admin console) and restarts the app if it stops, keeping the link. `start.cmd` still runs only the owner's address.
- Owner's phone: Admin → "Your phone" gives the owner's profile a private key (`POST/DELETE /api/profile/phone-link`, owner address only), so `<public link>/#key=…` opens the owner's data.
- **Admin console** (`/admin`, `api/admin.py`, owner's address only; the API refuses the public address even with a key). Its own screen (the root layout skips the planner shell for `/admin`), violet accent, tabs: **Overview** (counts, "Needs attention": sync errors, stale syncs, pending deletions, unnamed people, reports, offline link; latest activity; server facts), **People** (cards by **username**, never in-game names or UIDs; a login health dot; unnamed people show as "Visitor ab12"; the admin's own empty profile isn't listed), **Activity** (problem reports, imports/syncs), **System** (game-data check, phone link, database tables/rows, backups, "Back up now" via SQLite's backup API). On a cloud server open it with `admin.cmd`. **Public-site admins:** on People, the owner (own address only) can "Make admin" a profile with a passcode (≥8 chars, scrypt hash in `Profile.admin_pass_hash`, `Profile.is_admin`); that profile sees Admin on the public site and unlocks the console with the passcode (`POST /api/admin/session` → 12-hour in-memory token, sent as `X-Admin-Session` together with its profile key; 10 tries/hour). Access is "admin" there: overview, backups and game-data checks work; granting admin and the phone link stay owner-only (`services/admin_access.py`, `api/admin.py`). The Data page has no owner-only sections.
- **Accounts:** `Profile.username`, required at account setup (a prompt without "Later" once a profile has data; changeable on the Data page) and shown instead of in-game names everywhere. **Log out** (public site only): the browser forgets its key and shows the welcome page; data stays. **Logging in again** with the same HoYoverse account on an empty profile signs that browser in to the earlier profile (`ProfileKey`: one extra key per device; never the owner's profile), but only if a UID HoYoverse itself returned belongs to that login's link there: the HoYoLAB id comes from the visitor's own cookies and is public, so it proves nothing (2026-12-11); with the helper the key reaches the waiting page via `GET /api/link/handoff`, never the helper. **Delete my account** (`POST/DELETE /api/profile/deletion`): everything (accounts, wishes, logins, reports, keys) is deleted 7 days later by `services/cleanup.py` (hourly) unless cancelled; syncing pauses meanwhile and a banner shows the date.
- Hosted mode (`app/hosting.py`): per-visitor rate limits (new profiles, imports, logins, syncs, UID lookups, feedback, and all /api), visitor = `PP_CLIENT_IP_HEADER` (cf-connecting-ip / fly-client-ip) or the connection; request size cap (`PP_MAX_BODY_MB`); security headers (+HSTS when hosted); no API docs page; local-only endpoints refuse. All mode checks read the running app's settings (`SettingsDep` in `api/deps.py`).
- Profiles: one per browser, created once even with parallel first requests, kept in memory if storage is blocked; a private link (`/#key=…`, Data page) opens it elsewhere; an unknown key starts a fresh profile. Keys are stored hashed.
- "Report a problem" (footer → `/feedback`, table `feedback`), read on the admin console's Activity tab. Hosted wording on login pages.
- Speed: gzip on responses; the built site's fingerprinted files (`/_app/immutable/`) are cached for a year, `index.html` is `no-cache`.
- Cloud: the `Dockerfile` runs `app.serve` (public 8080, owner 8000 on `0.0.0.0,::`; the owner port is never published, so Admin goes through `fly proxy` or an SSH tunnel). `fly.toml` (Singapore, always on) and `deploy/server/` (any Ubuntu server, e.g. AWS Lightsail Mumbai or Oracle Always Free: docker-compose with Caddy HTTPS, `setup.sh` (swap on small servers, Oracle's iptables, backup cron), `upload.ps1` from the PC; `PP_PUBLIC_URL` for the Admin page's link). Image and the compose stack are tested with Docker on the dev PC; it ran on AWS Lightsail from 2026-10-01 to 2026-12-15. Options and prices: `docs/research/hosting-options.md`.

## UID lookup without login

`sources/enka.py` reads a player's in-game showcase from Enka.Network (up to 12 characters with builds), normalised to the HoYoLAB roster shape (IDs matched to our data; artifact sets via the icon number; talents via `kit.talent_ids`). `POST /api/enka/{uid}` creates the account if needed, saves roster source "enka", and won't ask Enka again within 2 minutes. `repo.current_roster` prefers HoYoLAB, else the showcase. The home and Account pages have a "just your UID" form.

## Daily game-data refresh

- The generator lives in `app/gamedata/generate.py` (`scripts/update_gamedata.py` is a thin wrapper). While the app runs it checks Snap's `Meta.json` daily (`PP_GAMEDATA_REFRESH_HOURS`, default 24; one small request) and regenerates only if a file we use changed.
- Output goes to `backend/var/gamedata/` (`PP_GAMEDATA_DIR`) via a temp folder, and is swapped in only after a complete run that keeps at least 90% of items and every banner. The catalog then reloads and team/endgame caches clear. The repo's `data/` is never written by the app.
- `Catalog.load(data_dir, overlay_dir)` reads generated files from whichever folder has the newer `items.yaml` header date; hand-maintained files always come from `data/`. `data/snap_meta.json` records the upstream hashes the repo's files were built from.
- `GET /api/gamedata`, `POST /api/gamedata/refresh` (owner or a public-site admin); the Data page shows the date, and the admin console's System tab has "Check for updates".

## Upcoming banners and wishlist

- `/api/accounts/{uid}/schedule` returns current banners, any announced future banners in the data, and projected version dates (42-day cycle, phase-2 offset measured from the latest real banner).
- The wishlist is stored per account; the Planner's "Saving for" section shows odds by the target date and a savings target.
- **Character picker** (`CharacterPicker.svelte`, 2026-10-12): search by any part of a name, an element or a weapon type; "On the banners now", "Newest" (by `items.yaml → release`), then 5★ and 4★ A–Z. A name that matches no one can be saved as **not out yet** (`future: true`; letters only, `FUTURE_NAME`; odds as for any featured 5★; `released: false` until the game data has them). Unreleased characters are never added to `data/` from leaks; the player types them.
- No leak sources: future banner contents come only from official data. HoYoverse's own reveal posts on HoYoLAB are official (see the pull plan below); beta/leak sites never are.

## What to pull

The Planner's top card (`PullPlan.svelte`, `POST /api/accounts/{uid}/pull-plan` in `api/pulls.py`, with the Planner's budget and starting pity).

- **Now:** every featured character on the open character banners, 5★ and 4★, with the points it adds to your best team; for each 5★, the chance with every pull you'll have by the banner's end.
- **Coming:** announced banners in the game data (pulls count until the banner ends), characters HoYoverse has revealed (in the phase their skill showcase names; until then "expected" in the version after the reveal, until its phase 1 ends, with `phases` offering phase 2; 4★s left out), and "not out yet" names from the wishlist. Each gets odds if you save versus if you pull for each current 5★ first: `pity.planner.pull_then_save`, an exact DP (pull today until the 5★ comes or that banner's pulls run out, then save; pity, guarantee and Radiance carry over; checked against Monte Carlo). Revealed characters get odds but no team rating (no kit yet).
- **Verdict** (`_verdict`): +6 or more = pull, +3 = a nice extra, less = save; under 25% = out of reach. When pulling now costs a coming character 30+ points of chance, it becomes "X now, or save for Y": the player decides.
- **Would lift your teams most:** the best 5★ additions and when they're on a banner.
- **Can I get all of these?** (`AllOfThese.svelte`, `POST …/pull-plan/goals`): tick characters and "+ weapon" for current and coming 5★s (phase 1/2 for revealed ones). `pity.planner.plan_goals` is an exact DP over goals in deadline order from one budget (characters share pity, guarantee and Radiance; weapons share weapon pity, fate points 0 on each banner; two weapons on one banner, `Goal.banner`, help each other: missing the charted one often gives the other); it returns the chance of everything so far after each goal (checked against `character_curve`, `sequential` and `pull_then_save`), plus the rest's chance if you skip any one goal.

## Banner 4★s in team value

`_current_banner_names` includes each character event banner's featured 4★s, so the Teams page's Pull tab rates them; `banner_all` (was `banner_pair`) is your best team from your characters plus everyone new on the banners, using whoever fits; `banner_owned` lists featured characters you have (a copy is a constellation).

## Adventure Rank refresh

Syncs re-read the account list (`linking._refresh_accounts`, one light request), so AR and nickname follow the game; before, they were read only when linking.

## Reliability rules

How the app stays correct when outside services misbehave:

- **Banners from HoYoverse's notices:** Snap's data has a phase's banners up to 5 days after it opens (checked over 7 months), so `app.state.catalog` is the game data (`app.state.game_catalog`) plus `official_banners(...)` from the wish notices, with the ids the game data will use; set it only through `services/gamedata.use_catalog`. Snap's dates can also be wrong: `generate._close_abyss_gaps` (generator v6) fixes an Abyss period dated a month late.
- **Syncs never disappear:** whatever goes wrong, `last_sync_at` and `last_error` are written, so a broken link waits its 6 hours; unexpected errors become `sync_failed`; a failed Battle Chronicle read keeps the old data (only "hidden" replaces it).
- **Pages don't wait for HoYoLAB:** on-demand reads give up after `linking.ON_DEMAND_SECONDS`; the frontend asks for the saved copy first (`?refresh=false`), then the fresh one. Heavy endpoints are plain `def` (off the event loop).
- **The owner's address** (no key) answers only to `hosting.OWNER_HOSTS` names, and only to its own pages (`Origin`); uploads without a length are refused on the public one.
- **Frontend:** answers for an account or a question that's no longer on screen are dropped (`if (current !== uid)`, request numbers); `lib/roster.ts` keeps the roster in memory; tests use `data_until(catalog, version)` so a data update doesn't break them.

## Map page

`/u/[uid]/map`.

- The map of Teyvat (and Enkanomiya, The Chasm: Underground Mines, Ancient Sacred Mountain: whichever maps HoYoLAB publishes) with Shrines of Depths (all 8 regions, on by default), chests by kind, chest puzzles (Seelie, time trials, monuments…), oculi, and waypoints/domains; search adds any other HoYoLAB category (specialties, landmarks…).
- Source: the HoYoLAB Interactive Map's public API (`sources/hoyolab_map.py`): map list and tile layout, category tree, spots per top-level group (`data/map.yaml → groups`; ~16,000 spots on Teyvat, 130 KB gzipped), underground floor names, and a spot's note and screenshot (fetched when opened; only spots the page shows; own rate limit). `services/map_data.py` caches snapshots on disk (`<db folder>/map/`) and refreshes them after a day in the background; an old copy stays if HoYoLAB is down.
- Tiles (`{x}_{y}_P0` / `_N1…N3` WebP) and icons load from HoYoverse's CDN in the browser (Leaflet with a custom CRS: pixel = spot + `origin`). Spots are drawn on one canvas (`lib/teyvat.ts`): plain dots when zoomed out, HoYoLAB icons from 9 px, shrines always larger and on top, dashed rings for underground/indoor spots.
- **Our own sea:** HoYoverse's tiles paint a flat dark rectangle around the land. Tiles are drawn on canvases with that fill made see-through (`lib/mapSea.ts`: `keyOut` with each map's own fill from `FILL_BY_MAP`, so dark land near another map's fill stays; a canvas is marked `complete` once drawn, or Leaflet drops it on every zoom and the map flickers; removed canvases are freed at once for phones' canvas memory cap; canvas tiles get Leaflet's `plus-lighter` gap fix), over our own vector sea: faint stars and a gold star chart centred on the map, in a `sea` pane under the tiles (`seaShapes`, drawn by Leaflet's SVG renderer). A tile the browser can't read is drawn as it is (`paintTile`), and with no canvas to spare it's a plain `<img>`.
- HoYoverse doesn't expose which chests or shrines a player opened, so players tick spots off (`MapMark` per account; `PUT /api/accounts/{uid}/map/done`), one by one or "Tick all N on screen" (zoomed in, at most 150, only spots not under the panel, with undo).
- **Only what's left** (on by default) hides ticked spots plus what the Battle Chronicle proves done: every spot in a Teyvat nation whose listed chronicle regions (and their sub-regions) are all 100% explored (`map.yaml → explored`: HoYoLAB area id → region names; a missing/renamed region never counts), for layers with `done_when: explored` (shrines, chests, chest puzzles, waypoints); and oculus kinds whose count equals the spots on all published maps (`done_when: all_found`; exactly equal). Computed in `GET /api/accounts/{uid}/map → left`.
- Full screen: the layout drops its width limit, padding and footer on `/u/[uid]/map`; desktop has a floating, foldable panel, phones a row of quick-toggle chips and a bottom sheet. `…/map#at=x,y,zoom` opens the map at a spot. Spot lists carry `stride` (5 numbers a spot since areas were added; copies a browser cached earlier have 4).
- Linked accounts also get Battle Chronicle numbers (`hoyolab.fetch_progress`: chests opened and oculi found by kind, exploration % per region and area), read raw from `index` during syncs and when older than 6 h (`AccountProgress`); never changes privacy settings, and a hidden chronicle is saved as its message.
