# Module and feature checklist

Base: **Odoo 20 Community** + OCA modules + our add-ons. OCA modules come from OCA's 20.0 releases where they exist (`third_party20/`) and from our own ports of 19.0 otherwise (`oca20/`, see docs/PORTING_20.md). Status checked 1 Dec 2026.

Tags: **CE** = Odoo Community · **OCA** = free community module (repo/module) · **Build** = our add-on.
Sections: **1** = ordershed.com marketplace · **2** = back office · **3** = OrderShed Floor (every member company) · **4** = SaaS layer · **5** = AI.

Tick an item only when it is built **and** tested on a real or sample database.

## 1. Marketplace — ordershed.com

- [ ] One sign-up: Buy / Supply / Both, company profile, NDA acceptance; creates the linked Floor database — Build `ordershed_marketplace` + `floor_saas`
- [ ] Supplier area: onboarding checklist, certificates, offers, jobs, payouts — Build `ordershed_marketplace`
- [ ] RFQ form: part, qty, material, tolerance tier, finish, target date — Build
- [ ] Drawing upload (STEP, PDF, DXF), revision per RFQ — Build `floor_drawings`
- [ ] Quote view, accept, PO upload, advance payment instructions — CE portal + Build
- [x] Business checkout: pay in 30 days for approved buyers within their credit, PO number and PO upload, made-to-order lines waiting for a price beside the cart; API and MCP tools — Build `ordershed_shop` (tested on a sample database, 19 automated cases)
- [ ] Order timeline (Amazon-style): every status update, photos, inspection reports — Build
- [ ] Documents: invoices, CoC, inspection, packing list, CoO, CBAM — Build
- [ ] Past orders, reorder, messages with OrderShed team — CE portal + Build
- [ ] Never shows supplier identity on Managed orders — Build (rule)
- [ ] Direct orders (India): pick from 2–3 matched verified suppliers, supplier price + platform fee — Build (after GST check with CA)

## 2. Back office (internal)

- [ ] CRM: buyer leads, pipeline, website visitors — CE
- [ ] RFQ intake queue, DFM review notes — Build `ordershed_hub`
- [ ] Internal pricing calculator + dynamic rate card (machine × region × material) — Build
- [ ] Buyer quotes and sales orders, advance invoices — CE
- [ ] Job offer dispatch to eligible shops: accept / counter / decline, deadline, fallback shop — Build
- [ ] Shop onboarding: instant portal access, verification checklist, certifications, restricted categories — Build
- [ ] Shop scorecard: on-time %, rejection %, response time — Build
- [ ] Incoming inspection at OrderShed, final QC, NCR to shop — OCA `manufacture/quality_control_oca`, `quality_control_stock_oca` + Build
- [ ] Logistics: DHL / Shiprocket quotes and tracking — Build
- [ ] Export documents, editable Incoterms, CBAM per order — Build `floor_export_docs`, `floor_cbam`
- [ ] Buyer payments (Skydo / wire), shop payouts within 30 days of inspection (built: 30% PO advance, invoice upload on the supplier portal) — CE + Build
- [x] Shop payouts: MSME pay-by dates (45 days with signed terms, 15 without), three-way match and GSTR-2B holds, weekly batch with approval, bank upload file and payment advice; buyer payment reminders — Build `ordershed_payouts` (tested on a sample database, 5 automated cases)
- [ ] Approvals: every shop PO needs founder approval for now — CE purchase approval (amount threshold) + OCA `purchase-workflow/purchase_order_approved`
- [ ] KPI dashboards, cash-flow view — OCA `mis_builder`, `mis_builder_cash_flow` (ported to 20)
- [ ] Email and WhatsApp templates at defined triggers, approval before send — CE + Build (Decibyl)

## 3. OrderShed Floor (every member company)

Apps are pre-selected at sign-up by profile (Supply / Buy / Both); see docs/ARCHITECTURE.md.

### 3.1 Setup and master data
- [ ] Company, branches, users, roles; Tamil, Hindi, English — CE
- [ ] Machines / work centres: capacity, shifts, hourly cost — CE
- [ ] Unique part codes; OrderShed part numbers mapped to shop codes — CE + Build `floor_base`
- [ ] Barcodes and QR labels for parts, lots, jobs — OCA `stock-logistics-barcode/barcodes_generator_product`, `product_multi_barcode` + Build (camera scan)

### 3.2 Sales
- [ ] Customers, quotes, sales orders, pricelists, portal — CE
- [ ] Quote calculator from machine hours and material — Build
- [ ] CRM pipeline — CE

### 3.3 Purchase
- [ ] Vendors, RFQs, POs, vendor bills — CE
- [x] PO approval by limit, with reminders, escalation, cover and reset on change — `floor_approvals` on OCA `base_tier_validation` (our 20.0 port)
- [ ] Vendor chat, supplier portal — CE + Build

### 3.4 Inventory
- [ ] Raw material, WIP, finished stock, multi-location — CE
- [ ] Lots / heat numbers, scrap, reorder rules — CE + OCA `mrp_lot_number_propagation`
- [ ] Delivery challans, batch transfers — CE

### 3.5 Manufacturing
- [ ] BOMs, routings, MOs, work orders — CE
- [ ] Multi-level planning — OCA `mrp_multi_level`
- [ ] BOM change log — OCA `mrp_bom_tracking`
- [ ] Operator screen (tablet/phone): start, pause, finish, scrap, downtime reason — Build `floor_shopfloor`
- [ ] Drawing revisions with approval; only latest on floor — Build `floor_drawings` + OCA `mrp_attachment_mgmt`
- [ ] DFM notes per job — Build
- [ ] Subcontracting to other shops — CE + OCA `mrp_subcontracting_purchase_link`

### 3.6 Quality
- [ ] Inspection plans: incoming, in-process, final — OCA `quality_control_oca`, `quality_control_stock_oca`
- [ ] FAI, inspection, CMM, CoC report templates — Build `floor_quality`
- [ ] Test certificates, NCR, rework — OCA `management-system/mgmtsystem_nonconformity` + Build
- [ ] Photo / certificate upload via WhatsApp bot — Build (Decibyl)

### 3.7 Maintenance
- [ ] Preventive and breakdown maintenance, machine history — CE `maintenance` + OCA `maintenance_plan`, `maintenance_equipment_*`
- [ ] OEE from downtime logs — Build
- [ ] OEE from machine sensors — Build (paid add-on)

### 3.8 Accounting and compliance
- [ ] GST invoicing, credit notes, payments — CE `l10n_in`
- [ ] E-invoice, e-way bill — CE `l10n_in_edi`, `l10n_in_edi_ewaybill` (verify on 19 CE)
- [ ] Bank reconciliation — OCA `account-reconcile/account_reconcile_oca` (ported to 20)
- [ ] P&L, balance sheet, budgets — OCA `mis_builder`, `mis_builder_budget` (ported to 20: OCA's 20.0 branch is not migrated yet); tax balance — `account_tax_balance` (OCA 20.0)
- [ ] Ledgers, trial balance, aging — OCA `account_financial_report` (**not yet ported**: Odoo 20 removed account groups)
- [ ] Import Bill of Entry, customs duty in stock cost — CE `l10n_in_boe` (new in 20)
- [ ] Tally export / sync — Build `floor_tally_sync`

### 3.9 Export documents
- [ ] Commercial invoice, packing list, CoO, editable Incoterms — Build `floor_export_docs`
- [ ] CBAM / ESG data per order — Build `floor_cbam`
- [ ] Excel, Word, PDF export of every document — Build

### 3.10 People
- [ ] Employees, attendance, time off (incl. India leave rules), recruitment, expenses, timesheets — CE (installed and checked on 20, 1 Dec 2026)
- [ ] Operator skills per machine — Build
- [ ] Payroll (PF, ESI, TDS, PT) — OCA `payroll` base + Build India rules; ship last, CA-tested

### 3.11 OrderShed connection (Sourcing and Supply modes)
- [ ] Supply mode: receive job offers, accept / counter / decline — Build `ordershed_connector`
- [ ] Sourcing mode: post RFQs with drawings, track orders and documents, reorder — Build `ordershed_connector`
- [ ] Auto-sync status, QC docs, dispatch to Hub — Build
- [ ] OrderShed payment tracking (15-day payout) — Build
- [ ] Shop sees own scorecard — Build

### 3.12 Other MSME apps
| App | Source |
| --- | --- |
| Website, eCommerce, live chat, blog | CE |
| Email marketing, surveys, events | CE |
| Project, timesheets | CE |
| Point of sale | CE |
| Repairs | CE + OCA `mrp_repair_order` |
| Fleet, Discuss | CE |
| Helpdesk | OCA `helpdesk/helpdesk_mgmt` (+ `_sla`, `_rating`) |
| Documents | OCA `dms/dms` |
| E-signature | OCA `sign/sign_oca` |
| Approvals (general) | Done for purchase and sales orders: `floor_approvals` + our 20.0 port of OCA `base_tier_validation` (from 18.0) |
| Subscriptions / AMC | OCA `contract/contract`, `subscription_oca` |
| Field service | OCA `field-service/fieldservice` |
| Knowledge base / SOPs | OCA `knowledge/document_page` |
| Rental | Build (no OCA rental module on 19 yet) |
| Appointments | Build (or OCA if ported) |
| WhatsApp, VoIP | Build (Decibyl) |

## 4. SaaS layer (`floor_saas`)

- [ ] Provisioning from the ordershed.com sign-up → template DB copy → `<company>.floor.ordershed.com`
- [ ] Plans and app gating: Free · Starter · Pro · Export · Startup · Enterprise (per factory, user limits; partner suppliers get Pro free while active)
- [ ] 14-day Pro trial, then automatic fall-back to Free (paid apps read-only, no data deleted); reminders day 10 and 13
- [ ] Billing from the company's own Odoo, plan limits, extra users
- [ ] Assisted setup flow for Pro / Export
- [ ] Daily backups, staging, upgrade runbook, monitoring
- [ ] Data export when a shop leaves

## 5. AI (`floor_ai`, Claude API)

- [ ] Key in AWS Secrets Manager / server env var; test and live keys; Console spend limit — Build
- [ ] Read RFQ, PO and drawing PDFs into RFQs (Sonnet) — Build
- [ ] "Ask Floor" through the ORM with the user's access rights (Haiku) — Build
- [ ] Draft inspection reports and CoC from measured values — Build
- [ ] WhatsApp and voice updates in Tamil/Hindi (with Decibyl, Sarvam) — Build
- [ ] Quote helper: suggested machining time, approved by our team — Build
- [ ] Per-company metering, paid plans only, pause on monthly limit — Build

## 6. Left out on purpose

Odoo Studio (we customise for shops), Enterprise-only apps of any kind, and any Odoo name or logo in the product.

## Licence rules

- No Odoo Enterprise code, ever.
- OCA modules are AGPL-3: use them **unchanged**; put changes in our own add-ons.
- Changes to Odoo's own LGPL code (avoid) must be shared with users.
