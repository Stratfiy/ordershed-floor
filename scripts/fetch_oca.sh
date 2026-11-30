#!/usr/bin/env bash
# Fetch pinned OCA 19.0 repos and link the modules we use into third_party/all.
set -euo pipefail
cd "$(dirname "$0")/.."
BRANCH=19.0
declare -A MODS=(
  [manufacture]="quality_control_oca quality_control_stock_oca mrp_multi_level mrp_bom_tracking mrp_attachment_mgmt mrp_lot_number_propagation mrp_subcontracting_purchase_link mrp_repair_order mrp_warehouse_calendar"
  [account-reconcile]="account_reconcile_oca account_statement_base"
  [account-financial-reporting]="account_financial_report account_tax_balance mis_builder_cash_flow partner_statement"
  [mis-builder]="mis_builder"
  [stock-logistics-barcode]="barcodes_generator_abstract barcodes_generator_product product_multi_barcode"
  [maintenance]="base_maintenance maintenance_plan maintenance_equipment_ref maintenance_equipment_status"
  [management-system]="mgmtsystem mgmtsystem_nonconformity mgmtsystem_action document_page_procedure"
  [helpdesk]="helpdesk_mgmt helpdesk_mgmt_sla helpdesk_mgmt_rating"
  [dms]="dms"
  [sign]="sign_oca"
  [contract]="contract subscription_oca"
  [field-service]="base_territory fieldservice"
  [knowledge]="document_page document_knowledge"
  [payroll]="payroll"
  [purchase-workflow]="purchase_order_approved"
  [server-ux]="date_range"
  [stock-logistics-warehouse]="stock_warehouse_calendar"
  [reporting-engine]="report_xlsx report_xlsx_helper"
)
mkdir -p third_party/src third_party/all
for repo in "${!MODS[@]}"; do
  [ -d "third_party/src/$repo" ] || git clone -q --depth 1 -b "$BRANCH" "https://github.com/OCA/$repo" "third_party/src/$repo"
  for m in ${MODS[$repo]}; do
    if [ -d "third_party/src/$repo/$m" ]; then ln -sfn "../src/$repo/$m" "third_party/all/$m"
    else echo "WARN: $repo/$m not found on $BRANCH" >&2; fi
  done
done
echo "OCA modules linked in third_party/all"
