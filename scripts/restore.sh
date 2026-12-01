#!/usr/bin/env bash
# Restore one factory database from a backup made by scripts/backup.sh.
#   scripts/restore.sh <database in the backup> <date YYYY-MM-DD> [name to restore as] [daily|monthly]
# Restoring under a new name (the default adds "_restored") never overwrites a live database.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
db=$1; stamp=$2; target=${3:-${db}_restored}; prefix=${4:-daily}
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/$prefix/$db/$stamp.dump" "$work/db.dump"
aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/$prefix/$db/$stamp.files.tgz" "$work/files.tgz"
exists=$($COMPOSE exec -T db psql -U odoo -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$target'")
[ -z "$exists" ] || { echo "database $target already exists: choose another name" >&2; exit 1; }
$COMPOSE exec -T db createdb -U odoo "$target"
$COMPOSE exec -T db pg_restore -U odoo --no-owner -d "$target" < "$work/db.dump"
$COMPOSE run --rm -T --no-deps --user root --entrypoint sh odoo -c \
  "mkdir -p /tmp/r && tar -xzf - -C /tmp/r && rm -rf /var/lib/odoo/filestore/$target && { [ -d /tmp/r/$db ] && mv /tmp/r/$db /var/lib/odoo/filestore/$target || mkdir -p /var/lib/odoo/filestore/$target; } && chown -R odoo:odoo /var/lib/odoo/filestore/$target" < "$work/files.tgz"
echo "restored $db ($stamp) as $target"
