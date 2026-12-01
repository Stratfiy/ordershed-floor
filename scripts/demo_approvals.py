# Approval rules and a few live examples for the Floor demo shops.
# Run inside `odoo-bin shell -d <db>` after the shop seed:  exec(open("scripts/demo_approvals.py").read())
# People, vendors and amounts are invented for demos.
from datetime import timedelta

from odoo import Command, fields

import os

# local demos use "floor-demo"; a server sets its own in .env
DEMO_PASSWORD = os.environ.get("FLOOR_DEMO_PASSWORD") or "floor-demo"

company = env.company
owner = env.ref("base.user_admin")
company.write({"floor_approval_owner_id": owner.id})
owner.notification_type = "inbox"  # the demo has no mail server


def demo_user(name, login, groups):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    if not user:
        user = env["res.users"].create(
            {
                "name": name,
                "login": login,
                "password": DEMO_PASSWORD,  # local demo only
                "tour_enabled": False,
                "notification_type": "inbox",  # the demo has no mail server
                "group_ids": [Command.link(env.ref(g).id) for g in groups],
            }
        )
    return user


manager = demo_user("Lakshmi N", "manager", ["purchase.group_purchase_manager", "stock.group_stock_user"])
buyer = demo_user("Arun V", "buyer", ["purchase.group_purchase_user", "stock.group_stock_user"])

Rule = env["tier.definition"]
po_model = env["ir.model"]._get("purchase.order")
so_model = env["ir.model"]._get("sale.order")
tell = {"approve_sequence": True, "notify_on_pending": True, "notify_on_accepted": True,
        "notify_on_rejected": True, "notify_on_restarted": True}
if not Rule.search_count([("model", "=", "purchase.order")]):
    # the highest level number is asked first
    Rule.create(dict(tell, name="Purchase of ₹50,000 or more: purchase manager", model_id=po_model.id,
                     review_type="individual", reviewer_id=manager.id, floor_min_amount=50000, sequence=20))
    Rule.create(dict(tell, name="Purchase of ₹2,00,000 or more: owner", model_id=po_model.id,
                     review_type="individual", reviewer_id=owner.id, floor_min_amount=200000, sequence=10))
    Rule.create(dict(tell, name="Sale of ₹5,00,000 or more: owner", model_id=so_model.id,
                     review_type="individual", reviewer_id=owner.id, floor_min_amount=500000, sequence=10))

PO = env["purchase.order"]
if not env["tier.review"].search_count([("model", "=", "purchase.order")]):
    product = env["product.product"].search([("purchase_ok", "=", True), ("type", "=", "consu")], limit=1)
    vendor = PO.search([], limit=1).partner_id or env["res.partner"].create({"name": "Demo Steel Traders", "city": "Chennai"})

    def order(qty, price, ref):
        return PO.with_user(buyer).create({
            "partner_id": vendor.id, "partner_ref": ref,
            "order_line": [Command.create({"product_id": product.id, "product_qty": qty, "price_unit": price,
                                           "tax_ids": False})],
        })

    # 1. waiting for the purchase manager
    waiting = order(400, 180, "Monthly stock")
    waiting.with_user(buyer).request_validation()

    # 2. manager has approved, now waiting for the owner
    big = order(1700, 200, "Three-month contract")
    big.with_user(buyer).request_validation()
    big.with_user(manager).validate_tier()

    # 3. manager did not answer in time: escalated to the owner
    late = order(500, 190, "Urgent job material")
    review = late.with_user(buyer).request_validation()
    review.sudo().write({"pending_since": fields.Datetime.now() - timedelta(days=3),
                         "escalate_at": fields.Datetime.now() - timedelta(hours=2)})
    env["tier.review"]._cron_floor_follow_up()

    # 4. rejected, with the reason
    rejected = order(300, 260, "New supplier trial")
    review = rejected.with_user(buyer).request_validation()
    review.sudo().comment = "Rate is ₹40 a kg above our regular supplier. Ask for a revised quote."
    rejected.with_user(manager)._rejected_tier(review)

env.cr.commit()
print("approvals:", [(r.document_name, r.name, r.status, r.escalation_level) for r in env["tier.review"].search([])])
