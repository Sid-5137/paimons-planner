# Cloud hosting options (researched 2026-10-01)

Prices from the providers' own pages on 2026-10-01 unless marked "(2nd-hand)". They change often; re-check before paying.

## Picks
- **Best overall: Fly.io**, one always-on 512 MB machine in `sin` or `ams`, ~$3.50 (ams) to ~$4.25 (sin) a month incl. a 1 GB volume. Files are ready (`Dockerfile`, `fly.toml`); builds remotely; stable `https://<app>.fly.dev`; free TLS; daily volume snapshots. Easier web-dashboard alternative: **Railway Hobby**, $5 flat.
- **Best free: Oracle Cloud Always Free** (Arm VM), $0. Card for verification; free shape halved on 2026-06-15; "out of host capacity" errors are common; idle Always Free VMs can be reclaimed (under 20% CPU/network/memory over 7 days; this app is mostly idle); you run Linux yourself. Free fallback: Google Compute Engine e2-micro (US only, 1 GB RAM).
- **Keep it on the PC: named Cloudflare Tunnel + own domain**, ~$10/year for a .com (2nd-hand). Permanent link, home IP for HoYoverse calls, Admin page unchanged; down when the PC is off. Tailscale Funnel gives a free stable `*.ts.net` link (beta, fixed bandwidth limits).

## Comparison

| Provider | Monthly here | Free tier | Persistent disk | Always on | Ease | Notes |
|---|---|---|---|---|---|---|
| Fly.io | ~$3.3 (ams) / ~$4.05 (sin) + $0.15 disk | None (trial machines stop after 5 min); card required | Yes, $0.15/GB, daily snapshots | Yes (`min_machines_running = 1`, auto-stop off) | Medium-easy | No Mumbai any more (removed 2026-09-25) |
| Railway Hobby | $5 flat (includes $5 usage) | $5 trial, then $1/month credit | Yes, $0.15/GB, backups | Yes | Easiest | Client IP header `x-real-ip`; brief downtime on redeploy with a volume |
| Render | ~$7.25 | Free tier sleeps, no disk | Paid only, $0.25/GB | Yes on Starter | Easy | Header `x-forwarded-for` |
| Koyeb | $29+ for new accounts | Sleeps, no disks | Preview only | Paid | — | Not a fit |
| Northflank | ~$6 | Sandbox with 2 services; disk on free plan unconfirmed | Yes | Yes | Medium | Check the free plan first |
| Google Cloud Run | ~$40+ always on | Request-only CPU breaks background loops | No real disk (needs Litestream) | Only at that cost | Hard | Not a fit |
| Oracle Always Free | $0 | Arm 2 CPU / 12 GB, 200 GB disk | Yes | Yes, but idle reclaim | Hard (Linux) | Region at signup is permanent |
| GCE e2-micro | $0 (IPv4 cost unconfirmed) | 1 VM in US regions | Yes | Yes | Hard (Linux) | US only |
| Hetzner CX23 | ~€6 (DE/FI) | None | Yes | Yes | Hard (Linux) | US/SG servers cost more |
| DigitalOcean Droplet | $6 (1 GB) | Credits only | Yes | Yes | Medium-hard | Has Bangalore |
| DigitalOcean App Platform | $5 | — | No volumes | — | — | Not a fit for SQLite |
| AWS Lightsail | $5–7 | 3 months free | Yes | Yes | Medium-hard | Has Mumbai |
| PC + named Cloudflare Tunnel | $0 + domain | Tunnel free | PC disk | While the PC is on | Easy | Permanent link |

## HoYoverse and cloud IPs
No official statement found. HoYoLAB check-in scripts run fine from GitHub Actions ("the chance of [a Geetest challenge] is minimal"); Hoyo Buddy proxies some traffic to avoid rate limits. Expect extra captchas mainly on password login from cloud IPs; keep the browser helper / cookie linking as fallbacks and watch sync errors on the Admin page.

## Regions
HoYoLAB's global endpoints (`sg-public-api`, `public-operation-hk4e-sg`) look Singapore-based for every global server, so pick the region closest to friends: India → `sin`; Europe → `ams` (Fly/Railway) or `fra` (Render).

## Sources (accessed 2026-10-01)
fly.io/pricing · docs.fly.io/about/pricing · docs.fly.io/about/free-trial · docs.fly.io/reference/regions · github.com/superfly/docs/pull/2508 · docs.fly.io/volumes/snapshots · docs.fly.io/networking/request-headers · railway.com/pricing · docs.railway.com (plans, volumes, backups, regions, networking limits) · render.com/pricing.md · render.com/docs (free, disks, regions) · koyeb.com/pricing · northflank.com/pricing · docs.cloud.google.com (Cloud Run billing, CPU, storage mounts; free features) · docs.oracle.com Always Free resources · infoq.com/news/2026/07/oracle-cloud-free-tier-limits (2nd-hand) · docs.hetzner.com (price adjustment, IPv4) · digitalocean.com/pricing/droplets · docs.digitalocean.com App Platform limits · aws.amazon.com/lightsail/pricing · developers.cloudflare.com (TryCloudflare, remote tunnels) · tailscale.com/kb/1311/tailscale-funnel · ngrok.com/pricing · github.com/Thereallo1026/HoYoLAB-Checkin · github.com/seriaati/genshin.py/issues/134 · github.com/seriaati/hoyo-buddy

Not verified: Cloud Run per-instance rates; e2-micro IPv4 cost; Northflank free-plan disks; Hetzner backup price and Cloudflare .com price (2nd-hand); Oracle idle reclaim on pay-as-you-go; Lightsail container persistence; Tailscale Funnel on Windows.
