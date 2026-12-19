# Architecture

**OrderShed is the marketplace where companies buy or sell parts. OrderShed Floor is the operations package linked behind every OrderShed account.** Everything runs on Odoo 20 Community plus OCA modules and our own add-ons. Legal entity: NAutomation Labs Private Limited.

| Name | Who sees it | What it is |
| --- | --- | --- |
| **OrderShed** | Buyers and suppliers | The marketplace on ordershed.com: sign-up, buy parts, supply parts |
| **OrderShed Floor** | Every member company | Its own linked database to run operations (Free plan included, paid plans for more) |
| Back office ("Hub", internal name) | NAutomation Labs team only | OrderShed's own database: quotes, offers, QC, export, payments |

## How it connects

```
                    ordershed.com  (marketplace, one sign-up)
        ┌──────────── Buy parts ──── Supply parts ────────────┐
        │                                                      │
   Buyer account                                        Supplier account
        │                                                      │
   OrderShed Floor ◄──── OrderShed back office (our team) ────► OrderShed Floor
   BOMs, purchase, stock,   quotes, offers, QC, export,         jobs, production,
   assembly, inspection     payments, KPIs                      quality, stock, invoicing
```

1. A company signs up on ordershed.com and picks **Buy**, **Supply** or both.
2. Sign-up creates its **OrderShed Floor** database (`<company>.floor.ordershed.com`) on the Free plan, with apps pre-selected for its profile.
3. Buyers send RFQs and drawings; our team reviews, runs DFM and the internal pricing calculator, and quotes.
4. On a buyer PO, the back office sends **pre-priced job offers** to verified suppliers (accept / counter / decline).
5. The supplier runs the job in Floor; status, inspection reports, photos and dispatch sync back automatically and show on the buyer's order timeline.
6. The back office handles final QC, export documents, delivery, the buyer payment and the supplier payout (within 30 days of inspection; company setting, never past the MSME legal limit).

Buyers who only want parts never need to open Floor: it quietly keeps their order history and documents.

## Two order types

| | **Managed** (default) | **Direct** (India only) |
| --- | --- | --- |
| Price | One price from OrderShed, margin built in | Supplier's price + platform fee (start: 5%, lower on paid Floor plans) |
| Invoices the buyer | NAutomation Labs | The supplier; we invoice only the fee |
| Supplier identity | Hidden from the buyer | Buyer picks from 2–3 matched verified suppliers |
| Quality guarantee | Ours: inspection, documents, delivery | Lighter: we verify, track and mediate |
| Use for | Export, critical parts, first orders | Repeat, simpler parts for price-sensitive Indian buyers |

Before Direct goes live: confirm GST treatment (e-commerce operator / TCS) with the CA, and write Direct terms. Start with the buyer paying the supplier directly; escrow later through an RBI-licensed payment provider.

## Rules

- **Every trade goes through OrderShed.** No direct buyer–supplier deals inside Floor.
- **Data separation:** each company has its own database. Only OrderShed-related records flow to the back office; a company's own customers and prices stay private (opt-in only).
- **Pricing logic stays in the back office.** Suppliers see only the offer price.
- **One codebase:** the back office and every Floor are the same Odoo 20 Community + add-ons with different modules switched on.

## App profiles at sign-up

| Profile | Apps switched on |
| --- | --- |
| **Supply** (machine shop, fabricator) | Production, Quality, Machines, Stock, Sales, OrderShed app in Supply mode |
| **Buy** (startup, OEM, assembler) | Purchase, BOMs and revisions, Stock, Assembly, incoming inspection, OrderShed app in Sourcing mode |
| **Both** | Both sets |

Companies can switch apps on or off later, within their plan.

## Modules

| Module | Back office | Floor | Purpose |
| --- | --- | --- | --- |
| `ordershed_hub` | ✓ | | RFQ intake, DFM, internal pricing calculator, offer dispatch, Managed/Direct orders, supplier scorecards, payouts |
| `ordershed_marketplace` | ✓ | | ordershed.com sign-up (Buy / Supply), buyer order timeline, documents, supplier area |
| `ordershed_connector` | ✓ | ✓ | The OrderShed app in Floor: Sourcing and Supply modes; offers, status, QC docs, dispatch, payments |
| `floor_base` | ✓ | ✓ | Branding, Today and All apps screens, part codes, OrderShed part mapping, machines |
| `floor_shopfloor` | | ✓ | Operator screen: start, pause, finish, scrap, downtime (big buttons, Tamil/Hindi, voice) |
| `floor_quality` | ✓ | ✓ | Inspection, FAI/CMM/CoC templates, NCR and rework |
| `floor_drawings` | ✓ | ✓ | Drawing revisions and engineering change approval |
| `floor_export_docs` | ✓ | ✓ | Commercial invoice, packing list, CoO, editable Incoterms |
| `floor_cbam` | ✓ | ✓ | CBAM / ESG emissions data per order |
| `floor_tally_sync` | | ✓ | Invoice export/sync to Tally |
| `floor_ai` | ✓ | ✓ | Claude API: read RFQ/PO/drawing PDFs, "Ask Floor", draft inspection reports, WhatsApp/voice updates |
| `floor_saas` | Admin | | Provisioning, plans and app gating, 14-day trial falling back to Free, billing, backups |

WhatsApp and voice come from Decibyl (with Sarvam for Indian languages), through `ordershed_connector` and `floor_ai`.

## AI (`floor_ai`)

- **Key:** stored in AWS Secrets Manager or a server environment variable. Never in the repository or the database. Separate keys for test and live; monthly spend limit set in the Claude Console.
- **Access:** "Ask Floor" queries through the Odoo ORM as the asking user, so access rights apply (an operator cannot see salaries or prices).
- **Plans:** AI only on paid plans, metered per company; when the monthly limit is reached, AI pauses and the rest of Floor keeps working.
- **Models:** Haiku for chat and short drafts, Sonnet for PDF and drawing reading; batch and prompt caching for anything non-urgent or repeated.

## Hosting

- Back office and all Floor databases on our own Odoo 20 Community server on AWS (Mumbai), with daily backups and a staging server.
- The current Odoo Online (Enterprise) database keeps company accounting until we move it. Odoo Online cannot run custom modules, so the back office cannot live there.

## Odoo version (decided)

Odoo 20 Community. OCA had released few modules for 20.0, so we port the ones we need from 19.0 ourselves (`oca20/`, docs/PORTING_20.md). Status: 45 modules, 807/808 tests passing. 20 Community adds India Bill of Entry (`l10n_in_boe`), offline mode and the MRP improvements.
