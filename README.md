# OrderShed Floor

**OrderShed** is the marketplace where companies buy or sell parts. **OrderShed Floor** is the operations package linked behind every OrderShed account. One codebase, built on **Odoo 20 Community** + OCA modules + our add-ons:

- **ordershed.com** — sign up to buy parts, supply parts, or both
- **OrderShed Floor** — each member company's own linked database to run its operations
- **Back office** — the NAutomation Labs team's database: quotes, offers, QC, export, payments

A product of NAutomation Labs Private Limited.

## Docs
- [Architecture](docs/ARCHITECTURE.md) — marketplace + linked Floor, order types, rules, modules, AI
- [Modules](docs/MODULES.md) — full feature checklist, tagged CE / OCA / Build
- [Porting to 20](docs/PORTING_20.md) — how OCA modules are ported, and what changed

## Run locally
```
./scripts/fetch_oca20.sh    # OCA modules already released for 20.0 -> third_party20/
pip install -r requirements-oca.txt   # Python packages the OCA modules need
docker compose up -d        # Odoo 20 CE + Postgres on http://localhost:8069
```

## Layout
```
addons/        our add-ons (ordershed_*, floor_*)
third_party20/ OCA modules released for 20.0, unchanged (AGPL-3) — fetched, not committed
oca20/         our ports of OCA 19.0 modules to 20.0 (AGPL-3) — see docs/PORTING_20.md
third_party/   OCA 19.0 sources, input for porting — fetched, not committed
docs/          architecture and spec
scripts/       setup and provisioning
```

## Licence rules
No Odoo Enterprise code. OCA modules stay unchanged. No Odoo name or logo in the product.

## Demo shop

`scripts/demo_build.sh <odoo 20 dir> <python> floor_demo [db host]` builds a demo machine shop
("Demo Precision Works", Hosur; invented) with Floor branding, the OrderShed app in Supply mode,
Indian chart of accounts with GST, machines and a final-inspection checklist. It then runs one
OrderShed job end to end (offer → accept → production → inspection → dispatch → GST invoice →
payment) and leaves three more jobs at other stages. It also runs the shop's own business:
CRM pipeline, a customer order, raw material purchase with incoming inspection, a production
order through three work orders on the machines, delivery and GST invoice, vendor bill,
preventive maintenance plans and a breakdown request, a non-conformity, employees with
attendance, and a helpdesk ticket. Log in as `admin` / `floor-demo` (local demo only).

What is real and what is a stand-in today:
- Real: job offers, accept / counter / decline, sales order and manufacturing order creation,
  inspection, delivery, invoice, payment, stage tracking and the order timeline.
- Stand-in: offers are created inside the shop's database. Sending them from the OrderShed back
  office and pushing status back over the API is the next step (`ordershed_hub`).

## Second demo: a corrugated-box factory

`scripts/demo_build.sh <odoo 20 dir> <python> floor_cartons <db host> demo_cartons.py floor_base,l10n_in,sale_management,mrp,maintenance_plan,purchase,contacts,crm,hr_attendance,hr_holidays,quality_control_stock_oca,mgmtsystem_nonconformity`
builds "Demo Cartons" (invented): corrugator, printer-slotter, die cutter and folder-gluer; paper
bought by the kilo with a GSM and moisture check on arrival; 20,000 boxes made, tested for bursting
strength and compression, dispatched and invoiced with GST; a second order running and a third
waiting for paper. No OrderShed app: it shows Floor on its own, for any kind of factory.

## Today screen

`floor_base` adds the home screen: four headline figures, any OrderShed offer waiting for an answer,
the jobs on the shop floor, and every area of the factory with live counts. An area appears only
when its app is installed and the user may read it. App names are in factory language (Production,
Stock, Inspection, Machines, People).
