#!/usr/bin/env bash
# Build an OrderShed Floor demo database from scratch.
#
# From a source checkout:
#   scripts/demo_build.sh <odoo-bin dir> <python> <db> [db_host] [seed script] [modules]
# With the Docker setup (laptop or server), from the repo folder:
#   scripts/demo_build.sh docker <db> [seed script] [modules]
set -euo pipefail
R=$(cd "$(dirname "$0")/.." && pwd)
DEFAULT_MODS=floor_base,floor_akbar,floor_approvals,ordershed_connector,floor_mcp,l10n_in,maintenance_plan,purchase,contacts,crm,hr_attendance,hr_holidays,quality_control_stock_oca,mgmtsystem_nonconformity,helpdesk_mgmt

if [ "$1" = "docker" ]; then
  DB=$2; SEED=${3:-demo_shop.py}; MODS=${4:-$DEFAULT_MODS}
  cd "$R"
  COMPOSE=${COMPOSE:-docker compose}
  SCRIPTS=/mnt/scripts
  odoo() { $COMPOSE run --rm -T --no-deps odoo odoo "$@" --log-level=warn; }
  odoo_shell() { $COMPOSE run --rm -T --no-deps odoo odoo shell -d "$DB" --log-level=warn; }
  $COMPOSE exec -T db dropdb -U odoo --if-exists --force "$DB"
  $COMPOSE run --rm -T --no-deps --user root --entrypoint rm odoo -rf "/var/lib/odoo/filestore/$DB"
else
  ODOO=$1; PY=$2; DB=$3; HOST=${4:-localhost}; SEED=${5:-demo_shop.py}; MODS=${6:-$DEFAULT_MODS}
  AP="$ODOO/addons,$R/third_party20/all,$R/oca20,$R/addons"
  SCRIPTS=$R/scripts
  cd "$ODOO"
  odoo() { "$PY" odoo-bin --db_host="$HOST" --addons-path="$AP" "$@" --log-level=warn; }
  odoo_shell() { "$PY" odoo-bin shell --db_host="$HOST" --addons-path="$AP" -d "$DB" --log-level=warn; }
  dropdb -h "$HOST" --if-exists "$DB"
fi

odoo -d "$DB" -i base --without-demo=all --stop-after-init
# India first, so accounting installs the Indian chart of accounts and GST in rupees
echo 'env.company.write({"country_id": env.ref("base.in").id, "currency_id": env.ref("base.INR").id}); env.ref("base.INR").active=True; env.cr.commit()' | odoo_shell
odoo -d "$DB" -i "$MODS" --without-demo=all --stop-after-init
echo "exec(open('$SCRIPTS/$SEED').read())" | odoo_shell
# approval rules and live examples, when the approvals app is part of the build
if [[ ",$MODS," == *",floor_approvals,"* ]]; then
  echo "exec(open('$SCRIPTS/demo_approvals.py').read())" | odoo_shell
fi
echo "demo database $DB built"
