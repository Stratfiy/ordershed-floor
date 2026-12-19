# Seed a dummy business buyer for the OrderShed shop and an API user for testing.
# Run inside `odoo-bin shell -d <db>`:  exec(open("scripts/demo_buyer.py").read())
# Needs ordershed_shop and floor_mcp installed. Everything here is invented; safe to run twice.
#
# Prints, once: the buyer's login and password, and an API key for the shop API and /mcp.
import os
import secrets
from datetime import datetime, time, timedelta

from odoo import Command, fields

BUYER_LOGIN = "demo.buyer@ordershed.test"
BUYER_PASSWORD = os.environ.get("FLOOR_DEMO_PASSWORD") or "floor-demo"
API_LOGIN = "api.demo@ordershed.test"

company = env.company
company.write({
    "name": "OrderShed (demo back office)", "street": "SIPCOT Phase 1", "city": "Hosur", "zip": "635126",
    "country_id": env.ref("base.in").id, "state_id": env.ref("base.state_in_tn").id,
    "email": "office@ordershed.test",
})
if company.currency_id != env.ref("base.INR"):
    env.ref("base.INR").active = True
    company.currency_id = env.ref("base.INR")
if not env["account.account"].search_count([("company_ids", "in", company.id)]):
    env["account.chart.template"].try_loading("in", company, install_demo=False)
company.l10n_in_upi_id = "ordershed.demo@okaxis"  # invented; shows the UPI QR on invoices
website = env["website"].search([("company_id", "=", company.id)], limit=1)
website.name = "OrderShed shop (demo)"

# Taxes: GST 18% on sales, the rate for bearings, fasteners and machined parts
gst18 = env["account.tax"].with_context(active_test=False).search(
    [("type_tax_use", "=", "sale"), ("amount", "=", 18), ("company_id", "=", company.id),
     ("amount_type", "=", "group")], limit=1) or env["account.tax"].with_context(active_test=False).search(
    [("type_tax_use", "=", "sale"), ("amount", "=", 18), ("company_id", "=", company.id)], limit=1)
if gst18:
    gst18.active = True
    gst18.children_tax_ids.active = True
# buyers in other states pay IGST: the Indian chart ships it switched off
env["account.tax"].with_context(active_test=False).search(
    [("type_tax_use", "=", "sale"), ("amount", "=", 18), ("name", "=", "18% IGST S"),
     ("company_id", "=", company.id)]).active = True
made_to_order = env.ref("ordershed_shop.product_made_to_order")
if gst18:
    made_to_order.taxes_id = [Command.set(gst18.ids)]

# Catalogue with quantity prices
def product(name, price, hsn, ref):
    p = env["product.product"].search([("default_code", "=", ref)], limit=1)
    vals = {"name": name, "list_price": price, "sale_ok": True, "is_published": True,
            "default_code": ref, "l10n_in_hsn_code": hsn, "type": "consu"}
    if gst18:
        vals["taxes_id"] = [Command.set(gst18.ids)]
    return p.write(vals) and p if p else env["product.product"].create(vals)

bearing = product("Ball bearing 6204-2RS · 20 × 47 × 14 mm", 92, "84821011", "BRG-6204-2RS")
screws = product("Socket cap screw M6 × 16, A2 · box of 100", 640, "73181500", "SCR-M6X16-A2-100")
env["res.config.settings"].create({"group_product_pricelist": True}).execute()
pricelist = env["product.pricelist"].search([("name", "=", "Business prices (INR)")], limit=1) or \
    env["product.pricelist"].create({"name": "Business prices (INR)", "currency_id": company.currency_id.id,
                                     "company_id": company.id, "website_id": website.id})
for qty, price in ((50, 84), (200, 78)):
    item = pricelist.item_ids.filtered(lambda i: i.product_tmpl_id == bearing.product_tmpl_id and i.min_quantity == qty)
    vals = {"applied_on": "1_product", "product_tmpl_id": bearing.product_tmpl_id.id,
            "min_quantity": qty, "compute_price": "fixed", "fixed_price": price}
    item.write(vals) if item else pricelist.write({"item_ids": [Command.create(vals)]})

# Payment: pay now by bank transfer / UPI, or pay in 30 days for approved buyers
bank = company.partner_id.bank_ids[:1] or env["res.partner.bank"].create({
    "partner_id": company.partner_id.id, "account_number": "000000000000", "bank_name": "Demo bank (invented)",
})
env.ref("payment.payment_provider_transfer").write({"active": True, "is_published": True})
env.ref("payment.payment_provider_pay_on_invoice").write(
    {"active": True, "is_published": True, "name": "Pay in 30 days"})

# The buyer: a company in Pune (IGST, because we are in Tamil Nadu), with a stores contact who logs in
Partner = env["res.partner"]
buyer = Partner.search([("name", "=", "Deccan Motion Systems Pvt Ltd (demo)")], limit=1) or Partner.create({
    "name": "Deccan Motion Systems Pvt Ltd (demo)", "is_company": True,
})
buyer.write({
    "street": "Plot 14, Chakan MIDC Phase 2", "city": "Pune", "zip": "410501",
    "country_id": env.ref("base.in").id, "state_id": env.ref("base.state_in_mh").id,
    "l10n_in_gst_treatment": "regular", "vat": "27AAPFU0939F1ZV", "credit_limit": 200000,
})
buyer.action_os_approve_terms()
user = env["res.users"].with_context(active_test=False).search([("login", "=", BUYER_LOGIN)], limit=1)
if not user:
    user = env["res.users"].with_context(no_reset_password=True).create({
        "name": "R. Kulkarni (demo)", "login": BUYER_LOGIN, "email": BUYER_LOGIN,
        "group_ids": [Command.set([env.ref("base.group_portal").id])],
    })
user.write({"password": BUYER_PASSWORD, "active": True})
contact = user.partner_id
contact.write({"parent_id": buyer.id, "phone": "+91 98000 00210", "type": "contact"})

# Their cart: two catalogue lines, one made-to-order part priced and added, one still being priced
cart = env["sale.order"].search([("partner_id", "=", contact.id), ("state", "=", "draft"),
                                 ("website_id", "=", website.id)], limit=1)
if not cart:
    cart = env["sale.order"].create({
        "partner_id": contact.id, "website_id": website.id, "pricelist_id": pricelist.id,
        "order_line": [Command.create({"product_id": bearing.id, "product_uom_qty": 240}),
                       Command.create({"product_id": screws.id, "product_uom_qty": 10})],
    })
cart.pricelist_id = pricelist
cart._recompute_taxes()
cart._recompute_prices()  # quantity prices; quoted made-to-order lines keep their price
Pending = env["os.cart.pending"]
if not Pending.search([("order_id", "=", cart.id)]):
    housing = Pending.create({"name": "Motor housing, rev C · your drawing", "partner_id": contact.id,
                              "order_id": cart.id, "product_qty": 120, "reference": "OS-Q-2061",
                              "price_unit": 398, "lead_days": 18})
    housing.action_add_to_cart()
    tomorrow_6pm = datetime.combine(fields.Date.today() + timedelta(days=1), time(12, 30))  # 18:00 IST
    Pending.create({"name": "Drive shaft Ø20 × 180 · your drawing", "partner_id": contact.id,
                    "order_id": cart.id, "product_qty": 120, "promised_at": tomorrow_6pm})

cart._recompute_taxes()

# A team login for the API and /mcp: sales and read-only accounting rights
api_user = env["res.users"].with_context(active_test=False).search([("login", "=", API_LOGIN)], limit=1)
if not api_user:
    api_user = env["res.users"].with_context(no_reset_password=True).create({
        "name": "OrderShed API (demo)", "login": API_LOGIN,
        "group_ids": [Command.set([env.ref("base.group_user").id,
                                   env.ref("sales_team.group_sale_salesman_all_leads").id,
                                   env.ref("account.group_account_readonly").id])],
    })
api_user.password = secrets.token_urlsafe(24)  # nobody signs in as this user; it only holds keys
key = env["res.users.apikeys"].with_user(api_user).sudo().with_user(api_user)._generate(
    "rpc", "demo key", fields.Datetime.now() + timedelta(days=30))
env.cr.commit()

print("\n=== OrderShed shop demo ready ===")
print("Buyer login:    %s  /  %s" % (BUYER_LOGIN, BUYER_PASSWORD))
print("Cart:           %s, total %s %.2f, %d line(s) waiting for a price"
      % (cart.name, company.currency_id.name, cart.amount_total, len(cart.os_pending_ids.filtered(lambda p: p.state == "pending"))))
print("Pay in 30 days: approved, credit free %s %.0f" % (company.currency_id.name, buyer.os_credit_available))
print("API key (30 days, shown once): %s" % key)
