# OrderShed Floor

One codebase for all three sides of OrderShed, built on **Odoo 20 Community** + OCA modules + our add-ons:

- **Buyer side** — OrderShed portal on ordershed.com
- **Our side** — OrderShed Hub, the team's back office
- **Supplier side** — OrderShed Floor, the factory and MSME suite each shop runs

A product of NAutomation Labs Private Limited.

## Docs
- [Architecture](docs/ARCHITECTURE.md) — the three sides, how they connect, rules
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
