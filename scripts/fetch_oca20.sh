#!/usr/bin/env bash
# Fetch the OCA modules that OCA has already released for Odoo 20.0.
# Modules not yet released for 20.0 live in oca20/ (our ports, see docs/PORTING_20.md).
set -euo pipefail
cd "$(dirname "$0")/.."
BRANCH=20.0
declare -A MODS=(
  [account-financial-reporting]="account_tax_balance"
  [dms]="dms"
  [knowledge]="document_knowledge document_page"
  [maintenance]="maintenance_equipment_ref"
  [manufacture]="mrp_multi_level mrp_subcontracting_purchase_link mrp_warehouse_calendar"
  [reporting-engine]="report_xlsx report_xlsx_helper"
  [server-ux]="date_range"
  [stock-logistics-warehouse]="stock_warehouse_calendar"
)
mkdir -p third_party20/src third_party20/all
for repo in "${!MODS[@]}"; do
  [ -d "third_party20/src/$repo" ] || git clone -q --depth 1 -b "$BRANCH" "https://github.com/OCA/$repo" "third_party20/src/$repo"
  for m in ${MODS[$repo]}; do
    # the 20.0 branch can hold modules not migrated yet: link only installable ones
    if grep -q '"installable": False' "third_party20/src/$repo/$m/__manifest__.py"; then
      echo "skip $m (not migrated to 20.0 yet; port it into oca20/)"; continue
    fi
    ln -sfn "../src/$repo/$m" "third_party20/all/$m"
  done
done
echo "OCA 20.0 modules linked in third_party20/all"
