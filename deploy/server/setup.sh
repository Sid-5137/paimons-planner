#!/usr/bin/env bash
# Run on the server (Ubuntu) from the unpacked planner folder: bash deploy/server/setup.sh
# Safe to run again: it updates the app and keeps all data.
# Without a terminal it can run unattended: SITE_DOMAIN=… (and optionally PP_SECRET_KEY=…) in
# the environment. BUILD_ONLY=1 installs Docker and builds the app without starting it.
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n\033[1;33m%s\033[0m\n' "$*"; }

say "1/5  Installing Docker (first time only)..."
# Small servers (e.g. 512 MB on Lightsail) run out of memory building the website: add swap.
if [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 2000000 ] && ! swapon --show | grep -q .; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
if ! command -v docker >/dev/null; then
  sudo apt-get update -y
  sudo apt-get install -y docker.io docker-compose-v2 sqlite3
  sudo systemctl enable --now docker
fi

say "2/5  Opening ports 80 and 443 on this server..."
# Oracle's Ubuntu images block everything but SSH in iptables (on top of the cloud firewall);
# elsewhere these rules are simply already open.
for port in 80 443; do
  rule=(INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT)
  sudo iptables -C "${rule[@]}" 2>/dev/null || sudo iptables -I "${rule[@]}"
done
if ! command -v netfilter-persistent >/dev/null; then
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent
fi
sudo netfilter-persistent save

if [ "${BUILD_ONLY:-}" = 1 ]; then
  say "Building the app (it starts once the site's address is set)..."
  sudo docker build -q -t paimons-planner:latest -f ../../Dockerfile ../.. >/dev/null
  say "Built. Run this again with the site's address to start it."
  exit 0
fi

say "3/5  Settings..."
if [ ! -f .env ]; then
  domain="${SITE_DOMAIN:-}"
  key="${PP_SECRET_KEY:-}"
  if [ -z "$domain" ]; then
    read -rp "Your site's address (e.g. paimon.duckdns.org): " domain
  fi
  if [ -z "$key" ] && [ -t 0 ]; then
    echo "Linked-account encryption key: paste the one from your PC to keep linked accounts,"
    read -rp "or press Enter to make a new one: " key
  fi
  if [ -z "$key" ]; then
    key=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
  fi
  umask 077
  printf 'SITE_DOMAIN=%s\nPP_SECRET_KEY=%s\n' "$domain" "$key" > .env
  echo "Saved to deploy/server/.env (keep it private)."
fi

say "4/5  Building and starting the planner (the first build takes a few minutes)..."
sudo docker compose up -d --build

say "5/5  Daily backups at 04:00 (the last 14 are kept)..."
sudo tee /etc/cron.d/paimons-planner >/dev/null <<'CRON'
0 4 * * * root curl -fsS -X POST http://127.0.0.1:8000/api/admin/backup >/dev/null && find /var/lib/docker/volumes/*planner_data/_data/backups -name '*.db' -mtime +14 -delete
CRON

domain=$(grep '^SITE_DOMAIN=' .env | cut -d= -f2)
say "Done. In a minute your site is at: https://$domain"
echo "Admin page: on your PC run  ssh -i <key> -L 8000:127.0.0.1:8000 ubuntu@<server ip>"
echo "            then open http://localhost:8000/admin"
echo "Logs:       sudo docker compose -f $(pwd)/docker-compose.yml logs -f app"
