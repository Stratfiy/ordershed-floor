# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The fixed path of an order, from enquiry to closed.

Twelve steps, always in this order. A step is done only when Floor holds the record that proves it (the
table below says which). The AI never decides where an order is: it can only read this out.

Shops add what Floor cannot know by itself (material in, made, sent) as `os.order.update`. Buyers see
that a step was reached, never who the shop is or what it wrote.
"""
import re
from datetime import timedelta

from odoo import api, fields, models

# key, what the buyer reads, what must exist in Floor, who acts next, days before it counts as stuck
STEPS = [
    ("received", "Requirement received", "Enquiry or quotation exists", "us", 1),
    ("pricing", "Being priced", "Draft quotation exists", "us", 2),
    ("quoted", "Quote sent", "Quotation sent", "buyer", 0),
    ("confirmed", "Order confirmed", "Quotation accepted", "us", 1),
    ("placed", "Placed for manufacturing", "Every purchase order for it is confirmed", "shop", 3),
    ("making", "In manufacturing", "Shop says it started, or our production order runs", "shop", 0),
    ("testing", "Testing and inspection", "Parts received, sent for test, or an inspection report started", "us", 2),
    ("ready", "Passed and packed", "Every inspection report passed", "us", 2),
    ("shipped", "Shipped", "Every delivery to the buyer is done", "buyer", 0),
    ("delivered", "Delivered", "Buyer or our team recorded the arrival", "us", 2),
    ("invoiced", "Invoiced in full", "Nothing left to invoice", "buyer", 0),
    ("closed", "Paid and closed", "Every invoice is paid", None, 0),
]
KEYS = [s[0] for s in STEPS]
LABEL = {s[0]: s[1] for s in STEPS}

# what a shop may report, in order -> the step it proves for the buyer
SHOP_STEPS = [
    ("material", "Material has arrived", None),
    ("started", "Manufacturing started", "making"),
    ("made", "Manufacturing finished", "making"),
    ("testing", "In our own testing", "testing"),
    ("sent", "Sent to OrderShed or the buyer", "testing"),
    ("problem", "There is a problem or delay", None),
]
BUYER_STEPS = [("delivered", "Delivered"), ("problem_buyer", "Buyer reported a problem")]
DONE_PO = ("purchase", "done")


class OrderUpdate(models.Model):
    _name = "os.order.update"
    _description = "Order update from the shop, the buyer or our team"
    _order = "id desc"

    sale_id = fields.Many2one("sale.order", "Buyer order", index=True, ondelete="cascade")
    purchase_id = fields.Many2one("purchase.order", "Shop order", index=True, ondelete="cascade")
    step = fields.Selection([(k, lab) for k, lab, _s in SHOP_STEPS] + BUYER_STEPS, required=True)
    note = fields.Text(help="Seen by our team only.")
    expected = fields.Date("New expected date")
    by_id = fields.Many2one("res.partner", "From", readonly=True, default=lambda self: self.env.user.partner_id)


class SupplierJob(models.Model):
    _inherit = "os.supplier.job"

    sale_id = fields.Many2one("sale.order", "For buyer order", index=True,
                              help="Links the shop's work to the buyer's order so both can be tracked. Never shown to suppliers.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if self.env.context.get("os_sale_id"):
                vals.setdefault("sale_id", self.env.context["os_sale_id"])
        return super().create(vals_list)


class AiRequirement(models.TransientModel):
    _inherit = "os.ai.requirement"

    def action_add(self):
        """Jobs made from a buyer's requirement stay linked to that buyer's order."""
        return super(AiRequirement, self.with_context(os_sale_id=self.order_id.id)).action_add()


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    os_update_ids = fields.One2many("os.order.update", "purchase_id", "Shop updates")

    def os_shop_view(self):
        """This order as the shop itself may see it."""
        self.ensure_one()
        po = self.sudo()
        updates = po.os_update_ids.sorted("id")
        bills = po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel")
        posted = bills.filtered(lambda m: m.state == "posted")
        received = "receipt_status" in po._fields and po.receipt_status == "full"
        if po.state == "cancel":
            now, todo = "Cancelled", None
        elif po.state not in DONE_PO:
            now, todo = "Waiting for us to confirm the order", None
        elif posted and all(m.payment_state in ("paid", "in_payment") for m in posted):
            now, todo = "Paid", None
        elif bills:
            now, todo = "Invoice with us for payment", None
        elif received:
            now, todo = "Received by us", "Upload your invoice on the order page"
        else:
            last = updates.filtered(lambda u: u.step != "problem")[-1:]
            now = dict(OrderUpdate.step.selection).get(last.step) if last else "Order confirmed"
            todo = "Send us an update when the next stage starts" if last.step != "sent" else "We will confirm when it arrives"
        return {
            "order": po.name, "status": now, "your_next_step": todo,
            "due": fields.Date.to_string(po.date_planned.date()) if po.date_planned else None,
            "amount": "%s %s" % (po.currency_id.name, "{:,.2f}".format(po.amount_total)),
            "lines": ["%g x %s" % (line.product_qty, line.name) for line in po.order_line if not line.display_type][:10],
            "updates": [{"when": fields.Date.to_string(u.create_date.date()), "what": dict(OrderUpdate.step.selection)[u.step]} for u in updates],
            "pay_by": [fields.Date.to_string(m.os_pay_by) for m in posted if m.os_pay_by] or None,
            "page": po.get_base_url() + po.get_portal_url(),
        }


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_job_ids = fields.One2many("os.supplier.job", "sale_id", "Shop jobs")
    os_update_ids = fields.One2many("os.order.update", "sale_id", "Updates")
    os_step = fields.Char("Step", compute="_compute_os_step")
    os_step_no = fields.Integer("Step no.", compute="_compute_os_step")
    os_path_text = fields.Text("Order path", compute="_compute_os_step")

    def _compute_os_step(self):
        for so in self:
            path = so.os_path()
            so.os_step, so.os_step_no = path["label"], path["number"]
            so.os_path_text = "\n".join("%s  %d. %s%s" % (
                {"done": "✓", "now": "➜", "skipped": "–"}.get(s["state"], "○"), i + 1, s["label"],
                ", %s" % s["date"] if s["date"] else "") for i, s in enumerate(path["steps"])) + (
                    "\nProblem: %s" % path["problem"] if path["problem"] else "")

    def os_shop_orders(self):
        """The purchase orders behind this buyer order: from its jobs, or carrying its number as origin."""
        self.ensure_one()
        so = self.sudo()
        orders = so.os_job_ids.purchase_id
        if so.name and so.name != "New":
            exact = re.compile(r"(?<![\w/-])%s(?![\w/-])" % re.escape(so.name))
            orders |= self.env["purchase.order"].sudo().search([
                ("origin", "ilike", so.name), ("company_id", "=", so.company_id.id)]).filtered(lambda p: exact.search(p.origin or ""))
        return orders.filtered(lambda p: p.state != "cancel")

    def _os_evidence(self):
        """step -> date it was reached (or True when Floor holds no date), from Floor's own records."""
        self.ensure_one()
        so, seen = self.sudo(), {}
        shops = so.os_shop_orders()
        updates = so.os_update_ids | shops.os_update_ids
        reports = so.os_inspection_ids | self.env["os.inspection"].sudo().search([("purchase_id", "in", shops.ids)])
        out = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state != "cancel")
        receipts = shops.picking_ids.filtered(lambda p: p.picking_type_code == "incoming" and p.state == "done")
        invoices = so.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")

        seen["received"] = so.create_date
        if so.order_line or so.state != "draft":
            seen["pricing"] = so.create_date
        if so.state in ("sent", "sale"):
            seen["quoted"] = True
        if so.state != "sale":
            return seen, updates, reports
        seen["confirmed"] = so.date_order
        if shops and all(p.state in DONE_PO for p in shops):
            seen["placed"] = max((p.date_approve for p in shops if p.date_approve), default=True)

        def reported(step):
            return min(updates.filtered(lambda u: u.step == step).mapped("create_date"), default=None)

        made = reported("started") or reported("made")
        if not made and "mrp.production" in self.env:
            runs = self.env["mrp.production"].sudo().search([("origin", "ilike", so.name), ("state", "in", ("progress", "to_close", "done"))])
            runs = runs.filtered(lambda m: so.name in (m.origin or "").replace(",", " ").split())
            made = min(runs.filtered("date_start").mapped("date_start"), default=None)
        if made:
            seen["making"] = made
        tested = min([d for d in [reported("testing"), reported("sent"), min(reports.mapped("create_date"), default=None),
                                  min(receipts.filtered("date_done").mapped("date_done"), default=None)] if d], default=None)
        if tested:
            seen["testing"] = tested
        final = reports.filtered("result")
        if final and len(final) == len(reports) and all(r.result in ("pass", "conditional") for r in reports):
            seen["ready"] = max(reports.mapped("date"))
        if out and all(p.state == "done" for p in out):
            seen["shipped"] = max(out.mapped("date_done"))
        if reported("delivered"):
            seen["delivered"] = reported("delivered")
        # an advance invoice, or an invoice before the goods leave, does not move the order to the end
        if "shipped" in seen and so.invoice_status == "invoiced" and invoices:
            seen["invoiced"] = max(invoices.mapped("invoice_date"))
            if all(m.payment_state in ("paid", "in_payment") for m in invoices):
                seen["closed"] = True
        return seen, updates, reports

    def os_path(self):
        """Where this order is. {'key', 'label', 'number', 'steps': [...], 'problem', 'next', 'next_by'}"""
        self.ensure_one()
        if self.sudo().state == "cancel":
            return {"key": "cancelled", "label": "Cancelled", "number": 0, "problem": None, "next": None, "next_by": None,
                    "steps": [{"key": k, "label": LABEL[k], "state": "todo", "date": None} for k in KEYS]}
        seen, updates, reports = self._os_evidence()
        now = max(KEYS.index(k) for k in seen)
        steps = []
        for i, key in enumerate(KEYS):
            when = seen.get(key)
            # a step nobody recorded, but passed since: said openly, not shown as done
            state = "now" if i == now and key != "closed" else "done" if key in seen else "skipped" if i < now else "todo"
            day = None
            if when and when is not True:
                day = when if not hasattr(when, "hour") else fields.Datetime.context_timestamp(self, when).date()
            steps.append({"key": key, "label": LABEL[key], "state": state, "date": fields.Date.to_string(day) if day else None})
        problem = None
        if reports.filtered(lambda r: r.result == "fail") and now < KEYS.index("shipped"):
            problem = "Some parts did not pass our inspection. Our team is putting it right."
        elif updates[:1].step in ("problem", "problem_buyer"):
            problem = "A problem or delay was reported. Our team is on it."
        upcoming = STEPS[now + 1] if now + 1 < len(STEPS) else None
        return {"key": KEYS[now], "label": LABEL[KEYS[now]], "number": now + 1, "steps": steps, "problem": problem,
                "next": upcoming and upcoming[1], "next_by": STEPS[now][3]}

    def os_buyer_view(self):
        """This order as the buyer may see it: no shop, no cost, no internal notes."""
        self.ensure_one()
        so = self.sudo()
        path = self.os_path()
        base = so.get_base_url()
        sent = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state == "done")
        due = so.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted" and m.amount_residual > 0)
        what_now = {
            "quoted": "Open the quote to approve it or ask for a change.",
            "shipped": "Tell us when the parts arrive.",
        }.get(path["key"])
        priced = so.state in ("sent", "sale")
        return {
            "order": so.name, "your_reference": so.client_order_ref or None, "step": "%d of 12: %s" % (path["number"], path["label"]),
            "problem": path["problem"], "next": path["next"], "your_next_step": what_now,
            "asked_for_by": fields.Date.to_string(so.commitment_date.date()) if so.commitment_date else None,
            "total": "%s %s" % (so.currency_id.name, "{:,.2f}".format(so.amount_total)) if priced else "not priced yet",
            "lines": ["%g x %s" % (line.product_uom_qty, line.name) for line in so.order_line if not line.display_type][:10] if priced else [],
            "shipments": [{"on": fields.Date.to_string(p.date_done.date()), "carrier": p.os_carrier or None, "tracking": p.os_tracking_ref or None} for p in sent],
            "to_pay": [{"invoice": m.name, "amount": "%s %s" % (m.currency_id.name, "{:,.2f}".format(m.amount_residual)),
                        "due": fields.Date.to_string(m.invoice_date_due)} for m in due],
            "documents": [{"label": "%s %s" % (d["label"], d["ref"]), "url": base + d["url"]} for d in so.os_portal_documents()],
            "page": base + so.get_portal_url(),
            "steps": path["steps"],
        }

    # ------------------------------------------------------------ nothing gets stuck unseen
    @api.model
    def _os_chase(self):
        """Daily: a to-do for the owner of every order that sat too long in a step that waits for us or the shop."""
        limits = {key: (days, by) for key, _l, _p, by, days in STEPS if days and by != "buyer"}
        now, made = fields.Datetime.now(), 0
        admin = self.env.ref("base.user_admin")
        for so in self.search([("state", "in", ("draft", "sale")), ("create_date", ">", now - timedelta(days=365))]):
            if so.state == "draft" and not so.os_from_portal:
                continue
            path = so.os_path()
            days, by = limits.get(path["key"], (0, None))
            if not days:
                continue
            since = so._os_evidence()[0].get(path["key"])
            if not since or since is True:
                continue
            since = since if hasattr(since, "hour") else fields.Datetime.to_datetime(since)
            if since > now - timedelta(days=days):
                continue
            summary = "Move this order on: %s for over %d day%s" % (path["label"].lower(), days, "" if days == 1 else "s")
            if so.activity_ids.filtered(lambda a: a.summary == summary):
                continue
            so.activity_schedule("mail.mail_activity_data_todo", summary=summary, user_id=(so.user_id or admin).id,
                                 note="Next step: %s. Waiting for: %s." % (path["next"], "the shop" if by == "shop" else "us"))
            made += 1
        return made
