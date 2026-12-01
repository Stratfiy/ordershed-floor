#!/usr/bin/env bash
# Build the OrderShed Floor demo shop database from scratch.
# usage: scripts/demo_build.sh <odoo-bin dir> <python> <db> [db_host] [seed script] [modules]
set -euo pipefail
ODOO=$1; PY=$2; DB=$3; HOST=${4:-localhost}
SEED=${5:-demo_shop.py}
MODS=${6:-floor_base,floor_approvals,ordershed_connector,l10n_in,maintenance_plan,purchase,contacts,crm,hr_attendance,hr_holidays,quality_control_stock_oca,mgmtsystem_nonconformity,helpdesk_mgmt}
R=$(cd "$(dirname "$0")/.." && pwd)
AP="$ODOO/addons,$R/third_party20/all,$R/oca20,$R/addons"
cd "$ODOO"
dropdb -h "$HOST" --if-exists "$DB"
"$PY" odoo-bin --db_host="$HOST" --addons-path="$AP" -d "$DB" -i base --without-demo=all --stop-after-init --log-level=warn
# India first, so accounting installs the Indian chart of accounts and GST in rupees
echo 'env.company.write({"country_id": env.ref("base.in").id, "currency_id": env.ref("base.INR").id}); env.ref("base.INR").active=True; env.cr.commit()' \
  | "$PY" odoo-bin shell --db_host="$HOST" --addons-path="$AP" -d "$DB" --log-level=warn
"$PY" odoo-bin --db_host="$HOST" --addons-path="$AP" -d "$DB" \
  -i "$MODS" \
  --without-demo=all --stop-after-init --log-level=warn
echo "exec(open('$R/scripts/$SEED').read())" \
  | "$PY" odoo-bin shell --db_host="$HOST" --addons-path="$AP" -d "$DB" --log-level=warn
# approval rules and live examples, when the approvals app is part of the build
if [[ ",$MODS," == *",floor_approvals,"* ]]; then
  echo "exec(open('$R/scripts/demo_approvals.py').read())" \
    | "$PY" odoo-bin shell --db_host="$HOST" --addons-path="$AP" -d "$DB" --log-level=warn
fi
