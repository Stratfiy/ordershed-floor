#!/usr/bin/env bash
# Nightly backup of every factory database (everything except the demos) to S3:
# the database as a pg_dump file plus its attached files. Kept 35 days; the copy made
# on the 1st of a month is kept for a year (the bucket's lifecycle rules do the deleting).
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
[ -n "${BACKUP_BUCKET:-}" ] || { echo "BACKUP_BUCKET is empty: nothing backed up"; exit 0; }
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
demos=" $(for pair in ${DEMO_DBS:-}; do printf '%s ' "${pair%%:*}" "${pair%%:*}_new"; done)"
stamp=$(date +%F)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
dbs=$($COMPOSE exec -T db psql -U odoo -d postgres -Atc "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'")
status=0
for db in $dbs; do
  case "$demos" in *" $db "*) continue ;; esac
  if $COMPOSE exec -T db pg_dump -U odoo -Fc "$db" > "$work/$db.dump" \
     && $COMPOSE run --rm -T --no-deps --user root --entrypoint sh odoo -c "cd /var/lib/odoo/filestore && [ -d $db ] && tar -czf - $db || tar -czf - --files-from /dev/null" > "$work/$db.files.tgz" \
     && aws s3 cp --only-show-errors "$work/$db.dump" "s3://$BACKUP_BUCKET/daily/$db/$stamp.dump" \
     && aws s3 cp --only-show-errors "$work/$db.files.tgz" "s3://$BACKUP_BUCKET/daily/$db/$stamp.files.tgz"; then
    echo "$(date -Is) backed up $db"
    if [ "$(date +%d)" = "01" ]; then  # the copy that is kept for a year
      aws s3 cp --only-show-errors "$work/$db.dump" "s3://$BACKUP_BUCKET/monthly/$db/$stamp.dump"
      aws s3 cp --only-show-errors "$work/$db.files.tgz" "s3://$BACKUP_BUCKET/monthly/$db/$stamp.files.tgz"
    fi
  else
    echo "$(date -Is) BACKUP FAILED for $db" >&2; status=1
  fi
  rm -f "$work/$db".*
done
exit $status
