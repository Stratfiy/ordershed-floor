# Module and feature checklist

Base: **Odoo 20 Community** + OCA modules + our add-ons. OCA modules come from OCA's 20.0 releases where they exist (`third_party20/`) and from our own ports of 19.0 otherwise (`oca20/`, see docs/PORTING_20.md). Status checked 1 Dec 2026.

Tags: **CE** = Odoo Community · **OCA** = free community module (repo/module) · **Build** = our add-on.
Sides: **B** = buyer portal · **H** = our side (Hub) · **S** = supplier side (Floor).

Tick an item only when it is built **and** tested on a real or sample database.

## 1. Buyer side (B)

- [ ] Buyer sign-up, company profile, NDA acceptance — CE portal + Build `ordershed_buyer_portal`
- [ ] RFQ form: part, qty, material, tolerance tier, finish, target date — Build
- [ ] Drawing upload (STEP, PDF, DXF), revision per RFQ — Build `floor_drawings`
- [ ] Quote view, accept, PO upload, advance payment instructions — CE portal + Build
- [ ] Order timeline (Amazon-style): every status update, photos, inspection reports — Build
- [ ] Documents: invoices, CoC, inspection, packing list, CoO, CBAM — Build
- [ ] Past orders, reorder, messages with OrderShed team — CE portal + Build
- [ ] Never shows partner shop identity — Build (rule)

## 2. Our side — OrderShed Hub (H)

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
- [ ] Buyer payments (Skydo / wire), shop payouts within 15 days — CE + Build
- [ ] Approvals: every shop PO needs founder approval for now — CE purchase approval (amount threshold) + OCA `purchase-workflow/purchase_order_approved`
- [ ] KPI dashboards, cash-flow view — OCA `mis-builder/mis_builder`, `mis_builder_cash_flow`
- [ ] Email and WhatsApp templates at defined triggers, approval before send — CE + Build (Decibyl)

## 3. Supplier side — OrderShed Floor (S)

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
- [ ] PO approval by limit — CE purchase approval threshold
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
- [ ] P&L, balance sheet — OCA `mis_builder` (OCA 20.0); tax balance — `account_tax_balance` (OCA 20.0)
- [ ] Ledgers, trial balance, aging — OCA `account_financial_report` (**not yet ported**: Odoo 20 removed account groups)
- [ ] Import Bill of Entry, customs duty in stock cost — CE `l10n_in_boe` (new in 20)
- [ ] Tally export / sync — Build `floor_tally_sync`

### 3.9 Export documents
- [ ] Commercial invoice, packing list, CoO, editable Incoterms — Build `floor_export_docs`
- [ ] CBAM / ESG data per order — Build `floor_cbam`
- [ ] Excel, Word, PDF export of every document — Build

### 3.10 People
- [ ] Employees, attendance, leave, recruitment, expenses — CE
- [ ] Operator skills per machine — Build
- [ ] Payroll (PF, ESI, TDS, PT) — OCA `payroll` base + Build India rules; ship last, CA-tested

### 3.11 OrderShed connection
- [ ] Receive job offers: accept / counter / decline — Build `ordershed_connector`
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
| Approvals (general) | Build (OCA `base_tier_validation` not yet on 19) |
| Subscriptions / AMC | OCA `contract/contract`, `subscription_oca` |
| Field service | OCA `field-service/fieldservice` |
| Knowledge base / SOPs | OCA `knowledge/document_page` |
| Rental | Build (no OCA rental module on 19 yet) |
| Appointments | Build (or OCA if ported) |
| WhatsApp, VoIP | Build (Decibyl) |

## 4. SaaS layer (`floor_saas`)

- [ ] Self-signup on floor.ordershed.com → template DB copy → `<shop>.floor.ordershed.com`
- [ ] Plans and app gating: Partner (free) · Starter · Pro · Export
- [ ] Trials, billing from the company's own Odoo, plan limits
- [ ] Assisted setup flow for Pro / Export
- [ ] Daily backups, staging, upgrade runbook, monitoring
- [ ] Data export when a shop leaves

## 5. Left out on purpose

Odoo Studio (we customise for shops), Enterprise-only apps of any kind, and any Odoo name or logo in the product.

## Licence rules

- No Odoo Enterprise code, ever.
- OCA modules are AGPL-3: use them **unchanged**; put changes in our own add-ons.
- Changes to Odoo's own LGPL code (avoid) must be shared with users.
