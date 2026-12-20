#!/usr/bin/env bash
# Floor health check. Runs every 5 minutes from floor-health.timer.
# Emails (through the AWS SNS topic in ALERT_TOPIC) once when something breaks, and once when it is fixed.
# Checks: Floor pages answer, the odoo/db/caddy services run, disk space, certificate expiry, last night's backup in S3.
set -uo pipefail
cd "$(dirname "$0")/.."
set -a; [ -f .env ] && . ./.env; set +a

: "${ALERT_TOPIC:?ALERT_TOPIC is not set in .env}"
REGION="${AWS_REGION:-ap-south-1}"
STATE=/var/lib/floor-health
mkdir -p "$STATE"
HOST="${HEALTH_URL_HOST:-nautomationlabs.floor.ordershed.com}"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
problems=()

# 1. Pages answer through the public address
for path in /web/login /shop; do
  code=$(curl -s -o /dev/null -m 20 -w '%{http_code}' "https://$HOST$path" || echo 000)
  [ "$code" = "200" ] || problems+=("page|Floor page https://$HOST$path answers $code instead of 200")
done

# 2. Services running
running=$($COMPOSE ps --services --filter status=running 2>/dev/null)
for svc in odoo db caddy; do
  echo "$running" | grep -qx "$svc" || problems+=("svc-$svc|Service '$svc' is not running")
done

# 3. Disk space
used=$(df --output=pcent / | tail -1 | tr -dc '0-9')
[ "${used:-0}" -lt 85 ] || problems+=("disk|Disk is ${used}% full")

# 4. Certificate expiry
end=$(echo | timeout 15 openssl s_client -servername "$HOST" -connect "$HOST:443" 2>/dev/null | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
if [ -n "$end" ]; then
  days=$(( ( $(date -d "$end" +%s) - $(date +%s) ) / 86400 ))
  [ "$days" -ge 14 ] || problems+=("cert|Security certificate for $HOST expires in $days days")
else
  problems+=("cert|Could not read the security certificate for $HOST")
fi

# 5. Last night's backup reached S3 (each company database, within 26 hours; demos are rebuilt nightly, not backed up)
demos=" $(for pair in ${DEMO_DBS:-}; do printf '%s ' "${pair%%:*}" "${pair%%:*}_new"; done)"
if [ -n "${BACKUP_BUCKET:-}" ]; then
  for db in $($COMPOSE exec -T db psql -U odoo -d postgres -tAc "select datname from pg_database where not datistemplate and datname <> 'postgres'" 2>/dev/null); do
    case "$demos" in *" $db "*) continue ;; esac
    last=$(aws s3 ls "s3://$BACKUP_BUCKET/daily/$db/" --region "$REGION" 2>/dev/null | grep '\.dump$' | sort | tail -1 | awk '{print $1" "$2}')
    if [ -z "$last" ]; then
      problems+=("backup-$db|No backup found in S3 for database $db")
    else
      age=$(( ( $(date +%s) - $(date -d "$last" +%s) ) / 3600 ))
      [ "$age" -le 26 ] || problems+=("backup-$db|Last backup of $db is $age hours old")
    fi
  done
fi

send() {
  aws sns publish --region "$REGION" --topic-arn "$ALERT_TOPIC" --subject "$1" --message "$2" >/dev/null 2>&1 \
    || echo "$(date -Is) could not send alert: $1" >&2
}

# Alert once per new problem
now_keys=()
for p in "${problems[@]}"; do
  key="${p%%|*}"; msg="${p#*|}"; now_keys+=("$key")
  if [ ! -f "$STATE/$key" ]; then
    echo "$msg" > "$STATE/$key"
    send "Floor alert: $msg" "$msg

Server: $(hostname), $(date '+%d %b %Y %H:%M %Z')
You'll get one more email when this is fixed."
  fi
done

# Tell once when a problem clears
for f in "$STATE"/*; do
  [ -e "$f" ] || continue
  key=$(basename "$f")
  if [[ ! " ${now_keys[*]} " =~ " $key " ]]; then
    send "Floor fixed: $(cat "$f")" "Cleared: $(cat "$f")
Server: $(hostname), $(date '+%d %b %Y %H:%M %Z')"
    rm -f "$f"
  fi
done

[ ${#problems[@]} -eq 0 ] && echo "$(date -Is) ok" || printf '%s\n' "$(date -Is) problems:" "${problems[@]}"
