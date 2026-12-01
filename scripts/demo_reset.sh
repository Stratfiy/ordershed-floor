#!/usr/bin/env bash
# Rebuild the demo databases listed in .env (DEMO_DBS="shop:demo_shop.py box:demo_cartons.py").
# Each one is built beside the live one and swapped in, so the demo is away for seconds.
# Factory databases are never touched: only names listed in DEMO_DBS are.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export COMPOSE="docker compose -f docker-compose.yml -f docker-compose.server.yml"
[ -f docker-compose.server.yml ] && [ -n "${ROOT_HOST:-}" ] || export COMPOSE="docker compose"
for pair in ${DEMO_DBS:-}; do
  db=${pair%%:*}; seed=${pair##*:}
  new="${db}_new"
  scripts/demo_build.sh docker "$new" "$seed"
  $COMPOSE stop odoo
  $COMPOSE exec -T db psql -U odoo -d postgres -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" -c "ALTER DATABASE \"$new\" RENAME TO \"$db\""
  $COMPOSE run --rm -T --no-deps --user root --entrypoint sh odoo -c \
    "rm -rf /var/lib/odoo/filestore/$db; [ -d /var/lib/odoo/filestore/$new ] && mv /var/lib/odoo/filestore/$new /var/lib/odoo/filestore/$db; chown -R odoo:odoo /var/lib/odoo/filestore || true"
  $COMPOSE start odoo
  echo "$(date -Is) demo $db rebuilt"
done
