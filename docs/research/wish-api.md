# getGachaLog API notes (verified 2026-09-29)

Sources: current code of Starward, genshin-wish-export, genshin.py (seriaati fork),
paimon-moe and jogerj/genshin-wish-url.

## Hosts
- Global: `https://public-operation-hk4e-sg.hoyoverse.com/gacha_info/api/getGachaLog`
- China: `https://public-operation-hk4e.mihoyo.com/gacha_info/api/getGachaLog`
- To pick one: use `game_biz` (`hk4e_global` / `hk4e_cn`) if present, otherwise the host domain. Keep the pasted query parameters.

## Request
- `authkey_ver=1`, `authkey` (URL-decoded), `lang`, `game_biz`, `gacha_type`, `size` (max 20), `end_id`.
- Results come newest first. Start with `end_id=0`, then pass the last `id` of each page.
- Stop on an empty page, a page shorter than 20, or an id that's already stored.
- Querying `gacha_type=301` also returns the `400` records.

## Response
- `{retcode, message, data: {list[], region}}`.
- `region` is one of `os_usa`, `os_euro`, `os_asia`, `os_cht`.
- Each record has `uid, gacha_type, item_id (usually ""), count, time, name, lang, item_type, rank_type, id`. All values are strings.
- `id` is 19 digits, beyond 2^53, so keep it as a string.
- `time` is server-local with no offset.

## Retcodes
- `-100` authkey error
- `-101` authkey timeout (links last about 24h)
- `-110` visit too frequently

Trackers wait 200–500 ms between pages. On `-110` they back off, up to about 60 s.

## UID → region
- The prefix is every digit except the last 8.
- 1/2/3 → cn_gf01 (UTC+8)
- 5 → cn_qd01 (UTC+8)
- 6 → os_usa (UTC-5, no DST)
- 7 → os_euro (UTC+1)
- 8 and 18 → os_asia (UTC+8)
- 9 → os_cht (UTC+8)

## History window
12 months since 4.5.

## Getting the URL on PC
1. Log file: `%USERPROFILE%\AppData\LocalLow\miHoYo\Genshin Impact\output_log.txt` (CN: `…\miHoYo\原神\`).
2. Find the data folder in the log with `.:/.+(GenshinImpact_Data|YuanShen_Data)`.
3. Cache file: `<data>/webCaches/<newest version folder>/Cache/Cache_Data/data_2`. Copy it first, because the game locks it.
4. Split the file on `1/0/` and take the last match of `https.+?game_biz=hk4e_(global|cn)`.
5. The URL is only there after the player opens Wish → History in the game.

## Mobile
- Android: `adb logcat`.
- iOS: an HTTPS sniffer.
- Neither is friendly for non-technical players; PC is the supported path.

## Other gachas
Miliastra Wonderland wishes use a different endpoint (`getBeyondGachaLog`) and don't affect pity. Ignore them.
