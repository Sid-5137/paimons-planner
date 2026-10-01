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

## Which option?

| | Cost | Up when your PC is off? | Link |
|---|---|---|---|
| **1. This PC** (`host.cmd`) | Free | No | Changes every time you start it |
| **2. Fly.io** | ~$4/month | Yes | Permanent |
| **3a. AWS Lightsail** (you have AWS) | First 3 months free on new accounts, then $5–7/month | Yes | Permanent (free duckdns name) |
| **3b. Oracle Cloud Always Free** | Free (needs a Visa/Mastercard card that works online) | Yes (Oracle may reclaim idle free servers) | Permanent (free duckdns name) |

Start with 1 today; for a permanent link use 3a (you already have AWS), 3b (free) or 2.
Prices and other providers: `docs/research/hosting-options.md`.

## Which region?

Choose by **where the people are, not the game server**. You and your friends are in India,
so pick an India region (AWS: Mumbai, unless your account is locked to another Region;
Oracle: Hyderabad or Mumbai; Fly has none, so Singapore). Your
Genshin accounts being on the Europe server doesn't matter: HoYoverse answers every global
server (Europe, Asia, America, TW/HK/MO) through the same HoYoLAB addresses, so the server's
location only changes how fast pages load for you.

**If you make the site public one day:**
- Keep the India server and turn on Cloudflare's free proxy in front of your domain: the
  site's files are then served from near each visitor worldwide; only data requests travel to
  India (a fraction of a second extra from Europe or America).
- Use a real domain (~$10/year) instead of duckdns.
- Rename it: "Paimon" is a HoYoverse character, so a public site shouldn't carry it.
- Don't rely on a free server that can be reclaimed; move to a paid host (Fly.io or a small
  VPS). Moving is easy: the database is one file and the app is one container.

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

## Option 2: Fly.io (paid, ~$4/month, least hassle)

For a permanent link that works with your PC off: one always-on small machine, about
**$3.50 (Amsterdam) to $4.25 (Singapore) a month** (checked 2026-10-01). Fly has no free
tier and no India region any more; `fly.toml` uses Singapore (`sin`); switch to `ams` if your
friends are mostly in Europe. You create the account and add a card yourself; everything
else is ready in this repo (`Dockerfile`, `fly.toml`). Fly builds the image on its servers.

1. Install flyctl (`winget install --id Fly-io.flyctl`), then `fly auth login`.
2. In `fly.toml`, change `app = "paimons-planner"` to a unique name (and the region if you like).
3. Create the app and its storage (1 GB is plenty; daily snapshots are automatic):
   ```
   fly launch --no-deploy --copy-config
   fly volumes create planner_data --size 1 --region sin
   ```
4. Set the encryption key for linked accounts. Reusing this PC's key means nobody has to
   re-link after a move:
   ```
   cd backend
   uv run python -c "import keyring; print(keyring.get_password('paimons-planner','token-encryption-key'))"
   fly secrets set PP_SECRET_KEY=<the key it printed>
   ```
5. Deploy: `fly deploy`. The site is at `https://<your-app>.fly.dev`; check
   `https://<your-app>.fly.dev/api/meta` and `fly logs`.
6. **Your Admin page in the cloud:** run `fly proxy 8000:8000` on your PC, then open
   http://localhost:8000/admin. The owner's address (port 8000) is never public.
7. Optional own domain: `fly certs add planner.example.com` and add the DNS records it shows.

Notes:
- The machine stays on (`min_machines_running = 1`), so auto-sync, the daily game-data
  refresh and the 7-day account deletions keep running.
- Moving everyone from the PC version: stop `host.cmd`, then `fly sftp shell` and
  `put backend/var/planner.db /data/planner.db`, then `fly machine restart`. Private links
  keep working with the new address (only the part before `/#key=` changes). With the same
  `PP_SECRET_KEY`, linked accounts keep working too.
- Logins from cloud servers may meet HoYoverse captchas a little more often than from home;
  the browser helper and cookie linking are the fallbacks. Watch the Admin page's sync errors
  in the first week.
- Cheaper or free alternatives (Railway $5 flat; Oracle Cloud Always Free, a do-it-yourself
  Linux server) and a permanent link for this PC (a named Cloudflare Tunnel with your own
  domain, ~$10/year) are compared in `docs/research/hosting-options.md`.

## Option 3: your own server (AWS Lightsail or Oracle Cloud)

A Linux server that stays on with your PC off. Everything on the server is done by one
script (`deploy/server/`: Docker, automatic HTTPS with Caddy, daily backups), sent from this
PC with one command. First create the server, with **3a** or **3b**, then do **B** and **C**.

### 3a. AWS Lightsail (you already have an AWS account)

About $5–7 a month; new AWS accounts get the first 3 months free on one $5, $7 or $12
Linux plan (offer details are on AWS's Lightsail pricing page). Then it's charged to the card
on your AWS account. Delete the instance to stop paying.

1. Open https://lightsail.aws.amazon.com → **Create instance**.
   - Region: **Mumbai (ap-south-1)** if your account allows it. Accounts on AWS's "new AWS
     experience" are locked to one selected Region (see AWS Settings → your project →
     Region): use that one. This project's account is locked to **Sydney (ap-southeast-2)**,
     which is a little slower from India but fine.
   - Platform **Linux/Unix** → Blueprint **OS Only** → **Ubuntu 24.04 LTS**.
   - Networking: **Dual-stack** (IPv4). Don't pick the IPv6-only plans.
   - Plan: **$7 (1 GB)** is comfortable; **$5 (512 MB)** works too (the setup adds swap
     memory). Pick one marked as free for 3 months if you see it.
   - Name it (e.g. `paimon-planner`) → **Create instance**.
2. On the instance → **Networking** tab:
   - **Create static IP** and attach it to the instance (free while attached). This is your
     **public IP**; it won't change on reboot.
   - IPv4 Firewall → **Add rule** → **HTTPS** (443). SSH (22) and HTTP (80) are already open.
3. Your SSH key: Lightsail → **Account** (top right) → **SSH keys** → download the
   **default key** for your Region (a `.pem` file). Save it somewhere safe, e.g. your Documents.
4. Recommended: AWS **Billing → Budgets → Create budget** → a monthly cost budget of e.g.
   $8 with an email alert, so nothing surprises you.

### 3b. Oracle Cloud Always Free (free)

The catches: Oracle verifies a card: credit, or a Visa/Mastercard debit card that works
online without a PIN, with online and international use turned on in your bank app (RuPay
won't work). Always Free isn't charged unless you upgrade. New free servers are sometimes
"out of capacity", and Oracle may reclaim Always Free servers that look idle.

1. Sign up at https://www.oracle.com/cloud/free/. The **home region** is permanent and
   can't be changed: pick **India South (Hyderabad)** or **India West (Mumbai)**, where you
   and your friends are (see "Which region?" above).
2. Menu → Compute → Instances → **Create instance**:
   - Image: **Canonical Ubuntu 24.04**.
   - Shape: **Ampere** → VM.Standard.A1.Flex, 1 OCPU and 6 GB memory is plenty (marked
     "Always Free-eligible").
   - Networking: create a new virtual cloud network with a **public subnet**, and keep
     "Assign a public IPv4 address" on.
   - SSH keys: **Generate a key pair** and download the private key (keep it safe; it's how
     you get in).
   - Create. If it says "Out of capacity", try another availability domain or try again later.
3. Note the instance's **Public IP address**.
4. Open the web ports: on the instance page → the subnet → its **Security List** → Add
   Ingress Rules: source `0.0.0.0/0`, TCP, destination port `80`; then again for `443`.

### B. A free web address (2 minutes)

Go to https://www.duckdns.org, sign in, create a subdomain (e.g. `paimon-planner`) and set
its IP to the server's public IP. Your site will be `https://my-planner.duckdns.org`.
(Your own domain works too: point an A record at the IP.)

### C. From this PC (one command)

1. Commit any changes, then in PowerShell from the project folder:
   ```
   powershell -ExecutionPolicy Bypass -File deploy\server\upload.ps1 -Server <public IP> -Key <path to the key file>
   ```
   It asks for your site's address and, optionally, your encryption key (only needed to keep
   linked accounts when moving data from the PC; get it with
   `cd backend; uv run python -c "import keyring; print(keyring.get_password('paimons-planner','token-encryption-key'))"`).
   The first build takes a few minutes (longer on a 512 MB server). Then open your
   `https://…duckdns.org` address.
2. **Your Admin page:** double-click **`admin.cmd`** in the project folder. It opens a private
   SSH tunnel to the server and shows http://localhost:8800/admin in your browser; press
   Enter in its window to close it. (The server's address and key are the defaults in
   `deploy/server/admin.ps1`; change them there if you move servers.) By hand:
   `ssh -i <key> -L 8800:127.0.0.1:8000 ubuntu@<public IP>`, then open
   http://localhost:8800/admin. The Admin address (port 8000 on the server) is never public.
   **Admin from the public site too:** in the console's People tab, press **Make admin** on
   your own profile (e.g. zoro) and choose a passcode. Then, logged in as that profile on the
   public site, **Admin** appears in the menu; it asks for the passcode and stays unlocked
   for 12 hours in that tab (**Lock** ends it sooner). Only `admin.cmd` can make or remove
   admins.
3. **Updating** after changes: commit, then run the same `upload.ps1` command again. Data and
   settings on the server stay.

Notes:
- Backups: every day at 04:00 into the server's data volume (14 days kept), plus "Back up
  now" on the Admin page. Lightsail and Oracle can also snapshot the whole server
  (Lightsail: Snapshots tab; Oracle: Block Volume → Backups).
- Moving your PC data across (optional; today's database is fresh anyway): stop `host.cmd`,
  run `scp -i <key> backend\var\planner.db ubuntu@<ip>:`, then on the server
  `cd paimons-planner/deploy/server && sudo docker compose cp ~/planner.db app:/data/planner.db && sudo docker compose restart app`.
- If the server is ever lost (an Oracle reclaim, a deleted instance), create a new one and
  repeat C, then restore a backup you downloaded earlier (Admin → Back up now, then `scp` it
  from the server).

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
