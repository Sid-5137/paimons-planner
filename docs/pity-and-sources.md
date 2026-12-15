# Pity rules and data sources

**Import flow:** wish URL → `sources/gacha_log` reads region host + params → pages through each banner newest→oldest, stopping at the first already-stored `id` → normalized records → repository merges by `id` → engine recomputes state from the full stored history.

## Data sources (all unofficial; no official public API)

| Data | Source | Auth | Notes |
|---|---|---|---|
| Wish history | `getGachaLog` endpoint | `authkey` from the wish-history URL | Valid ~24h, read-only. API host differs by region (global vs CN): derive it from the pasted URL. History only covers ~12 months, so persist every import. |
| Older wish history | UIGF v4 JSON file | n/a | Exported by other trackers; brings in history older than the API window. |
| Static game data | Snap.Metadata (community fork, MIT) and the UIGF item dictionary | None | Characters, weapons, banners, endgame periods, materials. Built into `data/` by `app/gamedata/generate.py`; the app refreshes its own copy daily. Sources compared in `docs/research/game-data.md`. |
| Showcase builds | Enka.Network `https://enka.network/api/uid/{uid}/` | None | Showcase characters only. Send a descriptive User-Agent, honor `ttl`, cache responses, back off on 429. |
| Full roster & inventory | GOOD-format JSON from scanners (e.g. Inventory Kamera) | n/a | Characters, weapons, artifacts, materials. The only source with the whole inventory. |
| **Linked HoYoverse account** | HoYoLAB via genshin.py, **pinned to git commit 86193a8** (the first with global `fetch_authkey`; switch to PyPI ≥1.7.31 when released) | Email/password via the app-login endpoint (captcha + email code handled step by step in `sources/hoyolab.py`), or pasted hoyolab.com cookies | Gives the wish authkey (no PowerShell), full roster with artifacts/substats, account stats. Password is never stored; the cookie set (incl. `stoken`, password-equivalent) is Fernet-encrypted with a key in Windows Credential Manager (`app/secret_box.py`) or `PP_SECRET_KEY`. Research: `docs/research/account-linking.md`. |
| Official news: reveals and banners (2026-11-10, 2026-12-11) | Genshin's official news on HoYoLAB (`bbs-api-os.hoyolab.com/community/post/wapi/getNewsList` type 3, `getPostFull`) | None | Public, read-only. HoYoverse posts each new character's reveal ("◆Name: …", "◆Title: …", "◆ Vision/Gnosis/…: <Element>") weeks before their banner. A **skill showcase** ~10 days before says when their banner opens (which phase), and an **Event Wishes Notice** 2–5 days before each phase lists every banner with its characters, weapons and dates. `sources/hoyolab_news.py` keeps only those facts plus the post's link, never the text or pictures (a post's text may only be in `structured_content`); `services/news.py` caches them (`<db folder>/news.json`; bump `CACHE_FORMAT` when what's kept changes). `services/gamedata.news_loop` refreshes it every 6 h. |
| Guide sites (e.g. Game8) | Links only | n/a | Their terms forbid reproducing, copying or modifying their content. No scraping, and no copying of builds, teams or rankings into `data/`. The UI may link out to them per character. |

> **Never take game facts from memory.** The game was at 7.2 on 2026-12-11 (7.3 from 2026-12-16), so anything remembered is probably out of date. Characters, banners, kits and the standard pool come from `data/`.

### `gacha_type` values
`100` Beginners' · `200` Standard · `301` Character Event · `400` Character Event 2 (returned when querying `301`; shares pity and guarantee; store the raw value, group as 301) · `302` Weapon Event · `500` Chronicled

### getGachaLog implementation notes
- The pasted URL is usually the in-game web page, not the API. Extract its query params (e.g. `authkey`, `authkey_ver`, `sign_type`, `region`, `game_biz`) and call the API host for that region.
- Request with `gacha_type`, `size=20` (max), `end_id` (last `id` of the previous page; `0` for the first page), and always `lang=en-us`.
- Records contain `id`, `uid`, `gacha_type`, `name`, `item_type`, `rank_type`, `time`, and `item_id` (often empty).
- **Order by `id`, not `time`.** All 10 wishes of a 10-pull share one timestamp.
- **Keep `id` as a string end to end.** It is 19 digits, beyond JavaScript's safe integer range.
- `time` is server-local with no timezone. The region comes from the UID prefix (`app/gamedata/regions.py`; newer UIDs can be 10 digits).
- Names are localized, so always request `en-us` and map names to game-data IDs.
- Throttle ~0.3–0.5 s between pages and back off on "visit too frequently". An expired or invalid authkey becomes a user-facing "get a fresh link" error. The return codes are in `docs/research/wish-api.md`.
- Importing thousands of wishes takes tens of seconds, so imports run as background jobs with progress.

## Pity mechanics

> The rules are unofficial. Keep **all** rates, thresholds and rule switches in `backend/app/pity/config.py` as typed frozen dataclasses, with a source comment next to every number. Re-check every patch; sources and confidence are in `docs/research/pity-rules.md`.

The model (the widely used community one):

| Track | 5★ base | Soft pity | Hard pity | 4★ | Featured 5★ rule |
|---|---|---|---|---|---|
| Character event (301 + 400) | 0.6% | +6%/pull from pull 74 | 90 | 5.1% base, jumps at pull 9, guaranteed by 10 | 50/50, guarantee after a loss, Capturing Radiance (5.0+) |
| Weapon event (302) | 0.7% | +7%/pull from pull 63 | 80 | 6.0% base, jumps at pull 8, guaranteed by 10 | 75% featured; Epitomized Path with 1 fate point (5.0+); fate points reset when the banner ends |
| Standard (200) | 0.6% | +6%/pull from pull 74 | 90 | as character | none |
| Chronicled (500) | as character (assumed) | as character (assumed) | 90 | as character | Chronicled Path: chosen target + fate point |
| Beginners' (100) | — | — | — | 20 pulls total | see `docs/research/pity-rules.md` |

Featured 4★: 50% on the character banner and 75% on the weapon banner, guaranteed after a miss.

### Rules the engine must respect
- **Pity carries over** between banners of the same track. All character event banners share pity and guarantee.
- **The 4★ counter** counts pulls since the last 4★. A 5★ doesn't reset it. If a 5★ lands when a 4★ is due, the 4★ comes on the next pull.
- **Won/lost 50/50:** a character-banner 5★ that was in the standard pool **at the time of the pull** is a loss. The pool changes over time (e.g. Tighnari and Dehya joined later), so `data/standard_pool.yaml` carries dates.
- **Capturing Radiance:** model it as a configurable counter/state machine. The API doesn't flag Radiance wins, so the counter is only as reliable as the history.
- **Weapon and Chronicled targets aren't in the API.** The user sets their charted weapon or chronicled target per banner in the UI. Without that, fate-point status is `unknown`.
- **`unknown` is a valid state.** When history starts mid-pity, the first 5★'s pity and outcome are `unknown`, and guarantee, Radiance and fate state may stay `unknown` until a later event resolves them. Never guess silently; let the user override (e.g. "I was guaranteed at the start").
- **Anomalies:** pity above hard pity in stored data means a gap or a misclassified wish. Flag it in the UI.
