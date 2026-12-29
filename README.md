# OrderShed Floor

**OrderShed** is the marketplace where companies buy or sell parts. **OrderShed Floor** is the operations package linked behind every OrderShed account. One codebase, built on **Odoo 20 Community** + OCA modules + our add-ons:

- **ordershed.com** — sign up to buy parts, supply parts, or both
- **OrderShed Floor** — each member company's own linked database to run its operations
- **Back office** — the NAutomation Labs team's database: quotes, offers, QC, export, payments

A product of NAutomation Labs Private Limited.

## Docs
- [Architecture](docs/ARCHITECTURE.md) — marketplace + linked Floor, order types, rules, modules, AI
- [Modules](docs/MODULES.md) — full feature checklist, tagged CE / OCA / Build
- [Decibyl](docs/DECIBYL.md) — the assistant: order path, rules, going live
- [Agents, offers, prepaid and milestone payouts](docs/AGENTS_AND_DEALS.md) — buyer stock, email sync, best fit, automatic shop payments
- [Porting to 20](docs/PORTING_20.md) — how OCA modules are ported, and what changed

## Run locally
```
./scripts/fetch_oca20.sh    # OCA modules already released for 20.0 -> third_party20/
docker compose up -d --build        # Odoo 20 CE + Postgres on http://localhost:8069
./scripts/demo_build.sh docker shop demo_shop.py      # optional: the machine-shop demo
```

## Run on a server

The same setup, with HTTPS in front. One database per address: `shop.floor.ordershed.com` opens the database `shop`.

```
git clone https://github.com/Stratfiy/ordershed-floor /opt/floor && cd /opt/floor
scripts/server_setup.sh floor.ordershed.com shop.floor.ordershed.com,box.floor.ordershed.com <backup bucket> /floor
scripts/demo_reset.sh       # builds the demo databases
```

- `scripts/server_setup.sh` writes `.env` with generated passwords (never in git), starts everything and schedules the nightly jobs.
- `scripts/server_deploy.sh` brings the server up to date with the repo.
- `scripts/backup.sh` (nightly) copies every factory database and its files to S3; `scripts/restore.sh` brings one back under a new name. Demo databases are not backed up: `scripts/demo_reset.sh` rebuilds them every night.
- A new factory = a new database, its address added to `FLOOR_HOSTS` in `.env`, and a DNS record.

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

## Approvals

`floor_approvals` (ours, AGPL) on top of the OCA approval engine (`base_tier_validation`, ported from 18.0).

- **Each company's own levels.** One rule per level, as many as needed (tested with five). Drag the rules list to set the order: the rule on top is asked first.
- **When a rule applies.** From an amount, and optionally only for chosen vendors or customers, item categories, or departments.
- **Who approves.** A named person, anyone in a group, the manager of the person who made the document, or a person named on the document. A group rule can need several approvals ("2 of 3").
- **Reminders and escalation.** No answer in the set hours (working hours by default): a reminder, then the approval also goes to the next person up. With nobody left it is flagged "Nobody is answering" and keeps reminding daily. Nothing is ever approved automatically.
- **Away and cover.** A user sets "Away until" and "Covered by" in their preferences; approved leave counts too. With no cover it goes up at once.
- **Four-eyes rule.** The person who made a document cannot approve it. The company's final approver is the exception.
- **A rejection needs a reason**, shown on the document.
- **Changes.** Changing quantity, price, lines or vendor resets the approval. Notes and dates do not. A confirmed order may grow by the company's tolerance (10%); more than that, or growing into a higher rule, is refused.
- Approval messages are internal notes: vendors and customers never see them.

Settings: company form, tab Approvals. Rules: Approvals > Rules. Covered for purchase and sales orders today; 58 automated cases in `addons/floor_approvals/tests`.

The demo logs in as `admin` (owner), `manager` and `buyer`, all with the demo password, to show the three sides.

## Today screen

`floor_base` adds the home screen: four headline figures, any OrderShed offer waiting for an answer,
the jobs on the shop floor, and every area of the factory with live counts. An area appears only
when its app is installed and the user may read it. App names are in factory language (Production,
Stock, Inspection, Machines, People).

## Sign in with Google

Floor can show a "Sign in with Google" button on the sign-in page. It is off until a Google client ID is entered.

1. In Google Cloud Console, create an OAuth client ID of type "Web application".
2. Add one authorised redirect URI per shop address: `https://<shop>.floor.ordershed.com/auth_oauth/signin`.
3. In Floor, open Settings, Integrations, tick "Google Authentication" and paste the client ID. Save.

Who can use it: a person whose Floor login name is their Google email address. The first Google sign-in ties
the two together, provided Google reports the email as verified. Logins such as `admin` or `buyer` cannot use
it until the login name is changed to the person's email.

Sign-up is open: anyone can create a login from the sign-in page or with Google. Such a person gets a portal
login only, with no back-office access, until the owner gives them a role under Settings, Users.

## Shop: business buying (`ordershed_shop`)

Amazon-style buying on the back office's website, for business buyers in India.

- **Pay in 30 days.** Odoo's "Pay on Invoice", renamed. A buyer sees it only when their company is approved (contact form, Invoicing tab, "Approve 30-day terms") and the order fits in the credit still free: credit limit minus unpaid invoices minus confirmed orders not yet invoiced. Everyone else pays now by bank transfer or UPI. Turn the payment method on in Website > Payment providers.
- **PO step.** Odoo's "Extra info" checkout step, switched on: PO number (goes on the order and invoice) and an optional PO upload.
- **Made to the buyer's drawing.** A part the shops are still pricing waits beside the cart ("Price coming by ..."), so the buyer can check out the rest. Sales > Waiting for a price: set the price, then "Add to buyer's cart". A quoted price is never changed by the pricelist or by tax changes at checkout.

API, with an API key (scope "rpc") as a Bearer token, running as the key's user:

```
GET  /shop/api/v1/buyer/<partner id>       terms, credit free, open carts, lines waiting for a price
POST /shop/api/v1/waiting                  {"email" or "partner_id", "lines": [{"part", "quantity", "reference", "details", "price_promised_by"}]}
POST /shop/api/v1/waiting/<id>/price       {"price_each", "lead_days", "add_to_cart": true}
```

It also adds two read-only tools to `/mcp`: `shop_waiting_for_price` and `shop_buyers_on_terms`.

Demo: `scripts/demo_build.sh <odoo dir> <python> shopdemo localhost demo_buyer.py floor_base,floor_mcp,ordershed_shop,l10n_in`
builds a back office in Hosur with an invented buyer in Pune (login `demo.buyer@ordershed.test`, password `floor-demo` locally),
a cart with catalogue and made-to-order lines, 30-day terms on a ₹2,00,000 limit, and prints a 30-day API key for the API and `/mcp`.

- **Send to my manager.** On the cart, a buyer can email the order to an approver. The approver opens it without logging in and replies to the buyer; each cart can be sent at most 5 times.

## Payouts and reminders (`ordershed_payouts`)

- **When a shop must be paid.** Each supplier's MSME type comes from its PAN record (Udyam micro / small / medium). For micro and small shops a bill shows "Pay by": our promise of 30 days after the goods were accepted (company setting "Pay shops within (days)"), but never later than the law allows for micro and small shops: 45 days if the shop has signed payment terms (tick on the supplier), 15 days if not. Every shop should sign the partner agreement, or the 15-day limit applies. "Goods accepted on" is filled from the last receipt of the purchase order when the bill is posted.
- **May we pay yet.** "Ready to pay" only when the bill does not exceed what was received (PO, receipt and bill match). Suppliers that are not micro or small also wait until the bill is matched in our GSTR-2B (Floor GST returns); micro and small shops are paid on time regardless.
- **Weekly batch.** Accounting > Vendors > Supplier payouts: "Add bills that are due" (cleared and due within a week of the pay date, or late), approve (not by the person who made the batch), download the bank upload CSV, pay in the bank, enter the UTRs, "Mark paid and send advice": payments are recorded and each shop gets a payment advice email.
- **Buyer reminders.** A daily job emails unpaid customer invoices 7 days before the due date, on it, and 7 days after, once each, quoting the buyer's PO number.

- **30% advance to shops.** Each purchase order carries "Advance to shop (%)", 30 by default (company setting). Once the PO is confirmed, the advance goes into the next payout batch; when the shop's bill is posted the advance is taken off it, so only the balance is paid.
- **Shops send their invoice on the portal.** On a confirmed PO in the supplier portal, the shop uploads its tax invoice (PDF or photo), number, date and total. Floor makes a draft bill for what is still unbilled, attaches the file and flags it if the shop's total differs from the PO. We post it after inspection.

## MCP endpoint for AI assistants

The `floor_mcp` add-on gives each shop a read-only [Model Context Protocol](https://modelcontextprotocol.io) endpoint
at `https://<shop>.floor.ordershed.com/mcp`, so an AI assistant can answer questions about the factory.

- Sign-in: an API key sent as `Authorization: Bearer <key>`. A person makes a key under their name,
  Preferences, Account Security, New API Key. The assistant sees exactly what that person can see.
- Read-only: there are no tools that change anything, and the route uses a read-only database connection.
- Tools: `factory_today`, `list_jobs`, `list_machines`, `money_to_collect`, `bills_to_pay`,
  `orders_to_deliver`, `pending_approvals`.
- Transport: JSON-RPC over HTTP POST. Server-sent events are not offered, so `GET /mcp` answers 405.

Try it:

```
curl -X POST https://<shop>.floor.ordershed.com/mcp \
  -H "Authorization: Bearer <key>" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"factory_today","arguments":{}}}'
```

## Blog (`floor_blog`)

Write posts in Floor (app "Blog"), readers see them on ordershed.com/blog/. Floor itself is never linked.

- **Write.** Title, short summary, topic, cover photo and what it shows, then the text. In the editor type `/` for headings, lists, tables and pictures.
- **Preview** opens the draft on the website behind a private key. **Publish** puts it live within about a minute; with a future "Publish on" date it waits until then. **Take off the website** makes its link stop working.
- **Who.** Settings > Users: "Writer" drafts, "Publisher" publishes. Only a publisher can change a live post. The administrator is a publisher.
- The web address is made from the title and is fixed once the post is live.
- Posts leave Floor as plain, cleaned HTML (`/site/v1/posts`, `/site/v1/post`, `/site/v1/blog-image`). Another site address: system parameter `floor_blog.site`.

Install on a database: `odoo -d <db> -i floor_blog --stop-after-init`.
