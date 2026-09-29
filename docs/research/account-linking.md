# Linking a global HoYoverse account (verified 2026-09-29)

Sources: genshin.py master `86193a8` (seriaati/genshin.py), hoyo-buddy `c36d83e`, Starward, Snap.Hutao.Remastered.

## Findings
- **Wish history from a link:** `client.fetch_authkey(uid)` calls `POST api-account-os.hoyoverse.com/binding/api/genAuthKeyByCookieToken`.
  - Needs `cookie_token_v2`, `account_id_v2` and `account_mid_v2`.
  - Added 2026-09-05; not yet on PyPI (1.7.30).
  - The authkey lasts 24h and is read-only.
- **Password login (app endpoint):**
  - Returns `stoken` + ids; `fetch_cookie_with_stoken_v2(token_types=[2,4])` mints `ltoken_v2` and `cookie_token_v2`.
  - Retcode `-3101` means a Geetest captcha (v3, or v4 through `gcaptcha4.captchami.com`), sent in the `x-rpc-aigis` header.
  - Retcode `-3239` means email verification (action ticket).
  - Keep one `x-rpc-device_id` for the whole flow.
  - Google, Apple and Facebook accounts have no password.
- **QR login:** not available for global accounts (the game SDK reports `qr_enabled:false`).
- **Cookie paste:** can't derive a `stoken` from pasted cookies, so pasted cookies expire and must be pasted again.
- **Roster:** `get_genshin_detailed_characters` returns every owned character with the equipped weapon and artifacts, including substats and roll counts.
  - It needs the HoYoLAB privacy setting "Character Details" (`DataNotPublic` / retcode 10102 otherwise).
- **Token sensitivity:** authkey < ltoken_v2 < cookie_token_v2 < **stoken (treat like the password)**.
- **Hosted mode:** logins from datacenter IPs risk `-3104`/`-3006` blocks, and hoyo-buddy uses a residential proxy. Prefer the cookie fallback for the Friends beta, or keep password login local-only.

## Update 2026-09-30: transaction logs
- `fetch_authkey(auth_appid="csc")` works for global accounts.
- The log endpoints are now on `public-operation-hk4e-sg.hoyoverse.com/common/hk4e_self_help_query/User/` (`GetPrimogemLog`, `GetCrystalLog`, `GetResinLog`).
  - Parameters: `authkey_ver=1`, `sign_type=2`, `authkey`, `lang`, `end_id`, `size=20`.
  - Each entry has `id`, `add_num` ("+5"/"-160"), `reason` and a server-local `datetime`.
- genshin.py's old `hk4e-api-os.hoyoverse.com` route returns 504.
- The owner's new account returned 1,195 primogem entries reaching back to day 1, so the balance is exact.
- There is no fate or Starglitter log.
