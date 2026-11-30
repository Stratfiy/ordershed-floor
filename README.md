# OrderShed Floor

One codebase for all three sides of OrderShed, built on **Odoo 19 Community** + OCA modules + our add-ons:

- **Buyer side** — OrderShed portal on ordershed.com
- **Our side** — OrderShed Hub, the team's back office
- **Supplier side** — OrderShed Floor, the factory and MSME suite each shop runs

A product of NAutomation Labs Private Limited.

## Docs
- [Architecture](docs/ARCHITECTURE.md) — the three sides, how they connect, rules
- [Modules](docs/MODULES.md) — full feature checklist, tagged CE / OCA / Build

## Run locally
```
./scripts/fetch_oca.sh      # pull pinned OCA modules into third_party/
pip install -r requirements-oca.txt   # Python packages the OCA modules need
docker compose up -d        # Odoo 19 CE + Postgres on http://localhost:8069
```

## Layout
```
addons/        our add-ons (ordershed_*, floor_*)
third_party/   OCA modules, unchanged (AGPL-3) — fetched, not edited
docs/          architecture and spec
scripts/       setup and provisioning
```

## Licence rules
No Odoo Enterprise code. OCA modules stay unchanged. No Odoo name or logo in the product.
