# Architecture

OrderShed is one product with three sides, all built on Odoo 19 Community plus our own add-ons.

| Side | Who uses it | Where it lives | What it does |
| --- | --- | --- | --- |
| **Buyer side** (OrderShed) | Buyers ordering parts | `ordershed.com` portal, on the Hub | RFQs, drawing upload, quotes, orders, live status, documents, invoices |
| **Our side** (OrderShed Hub) | NAutomation Labs team | Hub database (internal backend) | Review RFQs, DFM, internal pricing, send job offers to shops, QC, logistics, export documents, payments, KPIs |
| **Supplier side** (OrderShed Floor) | Partner and outside shops | One database per shop, `<shop>.floor.ordershed.com` | Runs the whole shop (factory OS + MSME apps) and receives OrderShed job offers |

Legal entity for all three: NAutomation Labs Private Limited.

## How they connect

```
Buyer ──> OrderShed portal (Hub DB) ──> OrderShed team (Hub backend)
                                             │
                     pre-priced job offer    │    status, QC docs, dispatch
                                             ▼
                    Shop A Floor DB   Shop B Floor DB   Shop C Floor DB
```

1. **Buyer** uploads a drawing and RFQ on the portal; sees only OrderShed, never the shop.
2. **Our team** reviews, runs DFM and the internal pricing calculator, and quotes the buyer.
3. On buyer PO, the Hub sends a **pre-priced job offer** to eligible shops (accept / counter / decline).
4. The accepting shop runs the job in **Floor**; status, inspection reports, photos and dispatch details sync back to the Hub automatically.
5. Shop ships to OrderShed; OrderShed ships to the buyer with export documents.
6. Hub tracks buyer payment and the shop payout (within 15 days).

## Rules

- **Data separation:** each shop has its own database. The Hub only sees data on OrderShed jobs, never the shop's own customers or prices (opt-in only).
- **Buyers never see shop identity**; shops never see buyer identity unless needed for compliance.
- **Pricing logic stays in the Hub** (internal); shops only see the offer price.
- **One codebase:** Hub and Floor are the same Odoo 19 Community + add-ons, installed with different module sets.

## Modules by side

| Module | Hub | Floor | Purpose |
| --- | --- | --- | --- |
| `ordershed_hub` | ✓ | | RFQ intake, DFM, internal pricing calculator, offer dispatch, shop scorecards, payouts |
| `ordershed_buyer_portal` | ✓ | | Buyer portal: RFQ, drawing upload, quotes, orders, status timeline, documents |
| `ordershed_connector` | ✓ | ✓ | Hub ⇄ Floor API: offers, status, QC docs, dispatch, payments |
| `floor_base` | ✓ | ✓ | Part codes, OrderShed part number mapping, machines, branding |
| `floor_shopfloor` | | ✓ | Operator tablet/phone screen: start, pause, finish, scrap, downtime |
| `floor_quality` | ✓ | ✓ | Inspection plans, FAI/CMM/CoC templates, NCR and rework |
| `floor_drawings` | ✓ | ✓ | Drawing revisions with approval; only the latest reaches the floor |
| `floor_export_docs` | ✓ | ✓ | Commercial invoice, packing list, CoO, editable Incoterms |
| `floor_cbam` | ✓ | ✓ | CBAM / ESG emissions data per order |
| `floor_tally_sync` | | ✓ | Invoice export/sync to Tally |
| `floor_saas` | Admin | | Self-signup, template DBs, plans, provisioning |

WhatsApp and voice updates come from Decibyl, integrated through `ordershed_connector`.

## Open decisions

- **Where the Hub runs.** Odoo Online does not allow custom modules, so the Hub cannot live on the current `nautomation-labs-work.odoo.com` database. Options: (a) Hub on self-hosted Community alongside Floor, with the Enterprise database kept for company accounting only; (b) move the Enterprise database to Odoo.sh and install the Hub modules there.
- **Odoo version (decided).** Start on Odoo 19 Community: OCA's 19.0 branches have the quality, accounting, barcode, helpdesk, sign and contract modules; 20.0 does not yet. Upgrade to 20 when those ports land. Note the company's own Enterprise database is on 20; Hub ⇄ that database sync goes through the API, so versions can differ.
