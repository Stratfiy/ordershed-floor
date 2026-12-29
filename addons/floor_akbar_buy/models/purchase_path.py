# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The fixed path of a purchase, from request to paid. As with buyer orders, a step counts only when
Floor holds the record that proves it, and the AI can only read it out."""
import re

from odoo import api, fields, models
from odoo.exceptions import UserError

STEPS = [
    ("asked", "Price asked"), ("priced", "Price received"), ("approved", "Approved"), ("ordered", "Order confirmed"),
    ("received", "Goods received"), ("billed", "Bill entered"), ("matched", "Bill matched and posted"), ("paid", "Paid"),
]
KEYS = [k for k, _l in STEPS]


def bill_number(text):
    """INV-0012/26, inv 0012 26 and INV001226 are the same number to a duplicate check."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    floor_need_id = fields.Many2one("floor.need", "Buying request", index=True, copy=False)
    floor_priced_on = fields.Date("Vendor's price entered on", copy=False)
    floor_no_date = fields.Boolean("No delivery date agreed", copy=False)  # Floor fills in today by itself; do not read that as a promise

    def _floor_due(self):
        """The delivery date someone really gave, or False."""
        self.ensure_one()
        return self.date_planned.date() if self.date_planned and not self.floor_no_date else False

    def _floor_late(self):
        return bool(self._floor_due()) and self._floor_due() < fields.Date.context_today(self)

    def _floor_bills(self):
        return self.sudo().invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel")

    def _floor_waits_for_approval(self):
        """True while a rule in Approvals, or Odoo's own two-step rule, holds this order."""
        self.ensure_one()
        if self.state == "to approve":
            return True
        return self.state in ("draft", "sent") and "review_ids" in self._fields and bool(self.review_ids) and self.validation_status != "validated"

    def floor_buy_path(self):
        self.ensure_one()
        po = self.sudo()
        bills = po._floor_bills()
        posted = bills.filtered(lambda m: m.state == "posted")
        ordered = po.state in ("purchase", "done")
        needs_ok = "review_ids" in po._fields and bool(po.review_ids)
        seen = {
            "asked": po.state != "draft" or bool(po.floor_priced_on),
            "priced": bool(po.floor_priced_on) or ordered,
            "approved": (needs_ok and po.validation_status == "validated") if needs_ok else ordered,
            "ordered": ordered,
            "received": ordered and po.receipt_status == "full",
            "billed": bool(bills) and po.invoice_status != "to invoice",
            "matched": bool(posted) and posted == bills and po.invoice_status == "invoiced",
        }
        seen["paid"] = seen["matched"] and all(m.payment_state in ("paid", "in_payment") for m in posted)
        reached = [i for i, k in enumerate(KEYS) if seen[k]]
        now = reached[-1] if reached else -1
        steps = [{"key": k, "label": lab, "date": None,
                  "state": "now" if i == now and k != "paid" else "done" if seen[k] else "skipped" if i < now else "todo"}
                 for i, (k, lab) in enumerate(STEPS)]
        return {"key": KEYS[now] if reached else "draft", "label": "Cancelled" if po.state == "cancel" else STEPS[now][1] if reached else "Draft",
                "steps": steps, "next": self._floor_next()}

    def _floor_next(self):
        """What has to happen now, in words, from the records."""
        self.ensure_one()
        po = self.sudo()
        if po.state == "cancel":
            return "Nothing: it is cancelled"
        if po._floor_waits_for_approval():
            return "An approver must answer"
        if po.state in ("draft", "sent"):
            return ("Send it to the vendor, or enter the price" if po.state == "draft" else "Wait for the vendor's price, then enter it"
                    ) if not po.floor_priced_on else "Compare and confirm the order"
        bills, todo = po._floor_bills(), []
        if po.receipt_status and po.receipt_status != "full":
            todo.append("Receive the goods%s" % (" (late)" if po._floor_late() else ""))
        if po.invoice_status == "to invoice":
            todo.append("Enter the vendor's bill")
        if bills.filtered(lambda m: m.state == "draft"):
            todo.append("Check and post the bill")
        if bills.filtered(lambda m: m.state == "posted" and m.amount_residual > 0):
            todo.append("Pay the vendor")
        return "; ".join(todo) or "Nothing: it is complete"

    def _floor_to_bill(self):
        """What the vendor may bill now, with tax: by Floor's own rule for each item (ordered or received)."""
        self.ensure_one()
        total = 0.0
        for line in self.order_line.filtered(lambda l: not l.display_type and l.qty_to_invoice > 0):
            total += line.tax_ids.compute_all(
                line.price_unit * (1 - (line.discount or 0) / 100.0), self.currency_id, line.qty_to_invoice, line.product_id, self.partner_id
            )["total_included"]
        return self.currency_id.round(total)


class AccountMove(models.Model):
    _inherit = "account.move"

    floor_paper_total = fields.Monetary("Total on the vendor's paper", copy=False,
                                        help="Typed or read from the vendor's own bill. Decibyl posts the bill only when Floor's total agrees.")

    def _floor_match(self):
        """Three-way match: ordered, received and billed, line by line. Returns (rows, problems)."""
        self.ensure_one()
        rows, problems = [], []
        if not self.invoice_line_ids.purchase_line_id:
            problems.append("The bill is not linked to a purchase order.")
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            order = line.sudo().purchase_line_id
            if not order:
                if self.invoice_line_ids.purchase_line_id:
                    problems.append("%s is on the bill but not on the order." % (line.name or "A line"))
                continue
            billed = sum(order.invoice_lines.filtered(
                lambda l: l.move_id.state != "cancel" and l.move_id.move_type == "in_invoice").mapped("quantity"))
            goods = order.product_id.type == "consu"
            rows.append([order.product_id.display_name or order.name, "ordered %g, received %g, billed %g" % (
                order.product_qty, order.qty_received, billed)])
            if goods and order.uom_id.compare(billed, order.qty_received) > 0:
                problems.append("%s: billed %g but received %g." % (order.product_id.display_name, billed, order.qty_received))
            if self.currency_id.compare_amounts(line.price_unit * (1 - (line.discount or 0) / 100.0),
                                                order.price_unit * (1 - (order.discount or 0) / 100.0)) > 0:
                problems.append("%s: billed at %g, ordered at %g." % (order.product_id.display_name, line.price_unit, order.price_unit))
        if not self.floor_paper_total:
            problems.append("The total on the vendor's paper is not entered.")
        elif abs(self.floor_paper_total - self.amount_total) > 1.0:  # bills in India are rounded to the rupee
            problems.append("The paper says %.2f and Floor says %.2f." % (self.floor_paper_total, self.amount_total))
        return rows, problems

    @api.model
    def _floor_bill_twice(self, vendor, number):
        """An earlier bill from this vendor with the same number, however it was typed."""
        same = self.sudo().search([("move_type", "=", "in_invoice"), ("state", "!=", "cancel"), ("ref", "!=", False),
                                   ("commercial_partner_id", "=", vendor.commercial_partner_id.id), ("company_id", "=", self.env.company.id)])
        found = same.filtered(lambda m: bill_number(m.ref) == bill_number(number))[:1]
        if found:
            raise UserError("Bill %s from %s is already in Floor (%s)." % (number, vendor.display_name, found.display_name))
