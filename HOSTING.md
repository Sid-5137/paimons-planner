# Hosting Paimon's Planner for friends

One app serves you and your friends from one database, at two addresses:

- **You:** http://localhost:8000, exactly as before (no key, your own data). Only this PC can
  open it.
- **Friends:** a public `https://` link. Every visitor gets a private profile (no passwords;
  nobody sees anyone else's data or yours), with protections for the public internet (rate
  limits per visitor, upload size cap, security headers, no API explorer).

Which address a request comes in on is the only thing that decides who is the owner, so no
visitor can pretend to be you. `start.cmd` still runs just your address, without the public
link; use one or the other.

## Option 1: from this PC (free)

**One time:** install Cloudflare's tunnel tool, which gives your PC a public `https://` link
without opening any ports on your router:

```
winget install --id Cloudflare.cloudflared
```

**Each time you want the site online:** double-click **`host.cmd`** (close `start.cmd`
first if it's open). It builds the site, starts the app (yours on port 8000, the friends'
address on 8001), opens the tunnel and prints the link (also copied to your clipboard), for
example `https://calm-river-1234.trycloudflare.com`. Send that link to your friends. Your
**Admin** page shows it too while `host.cmd` runs.

- Keep the window open. Closing it (or turning off / sleeping the PC) takes the site offline.
- The link changes every time you run `host.cmd`; send the new one. (A permanent link needs a
  free Cloudflare account with your own domain, or the cloud option below.) If the app itself
  restarts (an update, a crash), the window starts it again and the link stays the same.
- **Your own data on your phone:** Admin page → **Your phone** makes a private link
  to the friends' address that opens your profile. Making a new one turns the old one off.
- Everyone's data lives in `backend/var/planner.db` on this PC. Back it up by copying that
  file while the site is stopped. (Before the two were merged on 2026-10-01, friends had their
  own `hosted.db`; it was copied in by `backend/scripts/merge_db.py`, with backups in
  `backend/var/backups/`.)
- Read what friends send through "Report a problem":
  `cd backend` then `uv run python scripts/feedback.py`
- Logs if something goes wrong: `backend/var/app.log`, `backend/var/tunnel.log`.

### What your friends do

1. Open the link. The site makes them a private profile automatically.
2. Pick one way in:
   - **Link my HoYoverse account** (email and password; Google/Apple/Facebook sign-ups can set
     a password at account.hoyoverse.com). Gives everything: wishes, all characters, resin,
     primogems. The password passes through the site to HoYoverse once and is never stored.
   - **Just the UID**: shows the characters in their in-game showcase (up to 12) with builds,
     teams, endgame and artifacts, no login. They need "Show Character Details" on in the game.
   - **Import** a wish-history link (PC) or a UIGF file from another tracker.
3. The first time, the site asks them to **choose a username**. That's how they appear to
   you on the **Admin** page; in-game names and UIDs stay private.
4. To use the site on another device, they log in there with the same HoYoverse account
   (their planner comes back), or copy their **private link** from the **Data** page. Anyone
   with that link can see their data, so it's like a password.
5. **Log out** (sidebar or Data page) hides their planner on that browser; logging in again
   brings it back. **Delete my account** (Data page) erases everything after 7 days, unless
   they cancel.

Everything you'd want to check is on your **Admin** page (http://localhost:8000/admin,
only on this PC): who has joined, linked logins and sync errors, problem reports, the
database and backups.

### Privacy, in plain words

- Traffic is encrypted between friends and Cloudflare, and between Cloudflare and your PC.
  Cloudflare can technically see it in between, like any hosting provider.
- Linked accounts' HoYoverse login tokens are stored on your PC, encrypted with a key kept in
  Windows Credential Manager. Unlinking deletes them. Passwords are never stored or logged.
- Wish links (authkeys) are used once and never stored or logged.

## Option 2: the cloud (Fly.io), later

For a permanent link that works with your PC off. Costs roughly $2-5 a month. You create the
account and add a payment method yourself; everything else is ready in this repo
(`Dockerfile`, `fly.toml`).

1. Install flyctl (`winget install --id Fly-io.flyctl`), then `fly auth login`.
2. In `fly.toml`, change `app = "paimons-planner"` to a unique name, and `primary_region` to
   the region closest to your friends (`fly platform regions`).
3. Create the app and its storage (1 GB is plenty):
   ```
   fly launch --no-deploy --copy-config
   fly volumes create planner_data --size 1
   ```
4. Create the encryption key for linked accounts (keep it secret; losing it only means
   friends re-link):
   ```
   cd backend
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   fly secrets set PP_SECRET_KEY=<the key it printed>
   ```
5. Deploy: `fly deploy`. The site is at `https://<your-app>.fly.dev`.

Notes:
- With `min_machines_running = 0` the site sleeps when unused and wakes on the next visit;
  automatic account syncs only run while it's awake. Set it to 1 to keep syncing around the
  clock (costs a little more).
- Game data refreshes itself daily into the volume, same as on your PC.
- Moving everyone from the PC version: stop `host.cmd`, then upload `backend/var/planner.db`
  as `/data/planner.db` (`fly sftp shell`, then `put`). In the cloud everyone, you included,
  opens their profile with a private link (yours: make a phone link on the PC first). Their private links keep working
  with the new address (only the part before `/#key=` changes),
  but linked accounts must be linked again (the cloud has a different encryption key).

## Settings reference (environment variables)

| Variable | What it does | PC friends' site | Cloud |
|---|---|---|---|
| `PP_MODE` | `local` (one owner) or `hosted` (private profiles, protections); on the PC your own address is always `local` | `hosted` | `hosted` |
| `PP_DB_PATH` | Database file | `backend/var/planner.db` | `/data/planner.db` |
| `PP_GAMEDATA_DIR` | Where the daily game-data refresh writes | `backend/var/gamedata` | `/data/gamedata` |
| `PP_CLIENT_IP_HEADER` | Header with the visitor's address behind a proxy | `cf-connecting-ip` | `fly-client-ip` |
| `PP_SECRET_KEY` | Encryption key for linked accounts | Credential Manager | Fly secret |
| `PP_AUTO_SYNC_HOURS` | Re-sync linked accounts this often (0 = off) | 6 | 6 |
| `PP_GAMEDATA_REFRESH_HOURS` | Check for new game data this often (0 = off) | 24 | 24 |
| `PP_MAX_BODY_MB` | Largest upload accepted | 10 | 10 |
