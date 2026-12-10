#!/usr/bin/env bash
# First-time setup of a Floor server (Ubuntu with Docker). Run as root from the repo folder:
#   scripts/server_setup.sh <product address> <demo addresses, comma separated> [backup bucket] [secret store prefix]
#   scripts/server_setup.sh floor.ordershed.com shop.floor.ordershed.com,box.floor.ordershed.com my-bucket /floor
# Safe to run again: it keeps the passwords it made the first time.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT_HOST=$1; HOSTS=$2; BUCKET=${3:-}; SECRETS=${4:-}
secret() { openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c "${1:-24}"; }

if [ ! -f .env ]; then
  (umask 077; cat > .env <<EOF
DB_PASSWORD=$(secret 32)
DB_FILTER='^%d\$'
WORKERS=3
CRON_THREADS=1
ROOT_HOST=$ROOT_HOST
DEFAULT_HOST=${HOSTS%%,*}
FLOOR_HOSTS="${HOSTS//,/, }"
DEMO_DBS="shop:demo_shop.py box:demo_cartons.py"
FLOOR_DEMO_PASSWORD=$(secret 14)
BACKUP_BUCKET=$BUCKET
EOF
  )
fi
# The server's Odoo settings = the shared ones + a master password made once and kept.
# Outgoing mail settings added on the server (smtp_*, email_from, from_filter) are kept too.
master=$(sed -n 's/^admin_passwd = //p' config/odoo.server.conf 2>/dev/null || true)
mail=$(grep -E '^(smtp_[a-z_]+|email_from|from_filter) = ' config/odoo.server.conf 2>/dev/null || true)
{ cat config/odoo.conf; echo "admin_passwd = ${master:-$(secret 32)}"; [ -z "$mail" ] || echo "$mail"; } > config/odoo.server.conf
chmod 644 config/odoo.server.conf  # read by the odoo user inside the container

# Keep a copy of the secrets where the owner can read them (AWS Parameter Store, encrypted).
if [ -n "$SECRETS" ] && command -v aws >/dev/null; then
  set -a; . ./.env; set +a
  put() { aws ssm put-parameter --overwrite --type SecureString --name "$SECRETS/$1" --value "$2" >/dev/null; }
  put db_password "$DB_PASSWORD"
  put demo_password "$FLOOR_DEMO_PASSWORD"
  put master_password "$(sed -n 's/^admin_passwd = //p' config/odoo.server.conf)"
fi

scripts/fetch_oca20.sh
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
$COMPOSE build
$COMPOSE up -d

# Nightly jobs (server clock is UTC): backup 01:30 IST, demo rebuild 02:30 IST.
here=$(pwd)
unit() {  # name, description, script, time
  cat > "/etc/systemd/system/$1.service" <<EOF
[Unit]
Description=$2
[Service]
Type=oneshot
WorkingDirectory=$here
ExecStart=$here/scripts/$3
EOF
  cat > "/etc/systemd/system/$1.timer" <<EOF
[Unit]
Description=$2
[Timer]
OnCalendar=$4
Persistent=true
[Install]
WantedBy=timers.target
EOF
}
unit floor-backup "Floor: back up factory databases" backup.sh "*-*-* 20:00:00"
unit floor-demo-reset "Floor: rebuild the demo databases" demo_reset.sh "*-*-* 21:00:00"
systemctl daemon-reload
systemctl enable --now floor-backup.timer floor-demo-reset.timer
echo "Floor is set up. Build the demos now with: scripts/demo_reset.sh"
