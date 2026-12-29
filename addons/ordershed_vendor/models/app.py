# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Who sees the supplier app, and what its home and payout pages show."""
from odoo import api, fields, models
from odoo.http import request

from .check import SECTIONS

PAY = {"advance": ("When you accept the order", "Order accepted"), "inspected": ("When the parts pass our inspection", "Parts passed inspection"),
       "accepted": ("After delivery is accepted and your invoice matches", "Delivery accepted")}
PATHS = ("/my/supplier", "/my/supply", "/my/jobs", "/my/catalogue", "/my/payouts")


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _os_vendor_on(self):
        return str(self.env["ir.config_parameter"].sudo().get_str("ordershed_vendor.on") or "0").strip() == "1"

    def _os_vendor(self):
        """The supplier company of this login, or None."""
        if not self or self._is_public() or not self._is_portal():
            return None
        company = self.sudo().partner_id.commercial_partner_id
        return company if company.os_supplier_type else None

    def _os_vendor_app(self):
        """What the supplier's menu shows, or None when this page is not in the supplier app."""
        company = self._os_vendor() if self._os_vendor_on() else None
        if not company:
            return None
        here = request.httprequest.path if request else ""
        if not company.os_is_supplier_only() and not here.startswith(PATHS):
            return None  # this company also buys: the other pages are the buyer's
        Order = self.env["purchase.order"].sudo()
        return {"company": company, "check": company._os_check(), "both": not company.os_is_supplier_only(),
                "answer": Order.search_count([("partner_id", "child_of", company.id), ("os_answer", "=", "waiting"), ("state", "=", "purchase")]),
                "low": len(company.os_listing_ids.filtered("low")), "makes": company._os_does_make(), "sells": company.os_is_seller,
                "initials": "".join(w[0] for w in (self.name or "?").split()[:2]).upper()}

    def _os_app(self):
        return None if self._os_vendor_app() else super()._os_app()


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _os_does_make(self):
        return self.os_makes or self.os_supplier_type == "manufacturer"

    def _os_supply_orders(self):
        return self.env["purchase.order"].sudo().search([("partner_id", "child_of", self.id), ("state", "in", ("purchase", "done", "cancel")), ("os_answer", "!=", False)], order="id desc", limit=200)

    def _os_payouts(self):
        """Every payment to this supplier, from milestones, advances and invoices. No internal reasons."""
        self.ensure_one()
        rows, money = [], self.env.company.currency_id.format
        orders = self.env["purchase.order"].sudo().search([("partner_id", "child_of", self.id), ("state", "in", ("purchase", "done"))], order="id desc", limit=200)
        for po in orders:
            money = po.currency_id.format
            for s in po.os_step_ids.sorted("id"):
                amount = s.amount if s.state in ("ready", "sending", "paid", "failed") else po.currency_id.round(po.amount_total * s.percent / 100)
                state = {"waiting": ("later", PAY[s.kind][0]), "hold": ("check", "With our accounts team"), "ready": ("due", "Being paid"), "sending": ("due", "Sent to the bank"),
                         "failed": ("check", "The bank returned it. We are on it"), "paid": ("paid", s.paid_on and s.paid_on.strftime("%d %b %Y"))}[s.state]
                rows.append({"po": po, "what": PAY[s.kind][1], "amount": amount, "money": money(amount), "group": state[0], "text": state[1], "utr": s.utr, "payment": s.payment_id})
            if not po.os_step_ids:
                if po.os_advance_state in ("due", "paid"):
                    pay = po.os_advance_payment_id
                    rows.append({"po": po, "what": "Advance", "amount": po.os_advance_amount, "money": money(po.os_advance_amount), "group": "paid" if pay else "due",
                                 "text": pay.date.strftime("%d %b %Y") if pay else "In the next weekly payout", "utr": None, "payment": pay})
                for bill in po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state == "posted"):
                    paid = bill.payment_state in ("paid", "in_payment")
                    amount = bill.amount_total if paid else bill.amount_residual
                    rows.append({"po": po, "what": "Invoice %s" % (bill.ref or bill.name), "amount": amount, "money": money(amount), "group": "paid" if paid else "due",
                                 "text": "Paid" if paid else "By %s" % bill.os_pay_by.strftime("%d %b %Y") if bill.os_pay_by else "Being checked", "utr": None, "payment": None})
        sums = {g: self.env.company.currency_id.format(sum(r["amount"] for r in rows if r["group"] == g)) for g in ("later", "due", "check", "paid")}
        return {"rows": rows, "sums": sums}

    def _os_vendor_home(self):
        self.ensure_one()
        check, orders = self._os_check(), self._os_supply_orders()
        jobs = self.env["os.supplier.job"].jobs_for(self)
        quoted = self.os_quote_ids.mapped("job_id")
        todo = []
        for po in orders.filtered(lambda p: p.os_answer == "waiting" and p.state == "purchase"):
            todo.append(("inbox", "New order %s" % po.name, "%s, accept or decline" % po.currency_id.format(po.amount_total), "/my/supply/%d" % po.id, "Open"))
        for po in orders.filtered(lambda p: p._os_open_for_shop()):
            again = po.os_file_ids.filtered(lambda f: f.state == "fix")
            packed = po.os_shipment_ids.filtered(lambda s: s.state == "packed")
            sent = po.os_shipment_ids.filtered(lambda s: s.state in ("sent", "received"))
            if again:
                todo.append(("alert", "%s: send a file again" % po.name, again[0].note or "", "/my/supply/%d#files" % po.id, "Open"))
            for s in packed:
                todo.append(("truck", "%s is packed" % s.name, "Add the transporter when it leaves", "/my/supply/shipment/%d" % s.id, "Open"))
            if sent and not po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel"):
                todo.append(("doc", "%s: send your invoice" % po.name, "We need it to pay the last part", "/my/supply/%d#invoice" % po.id, "Send"))
        fresh = (jobs - quoted).filtered(lambda j: not j.is_sample or not check.verified_on)
        for job in fresh[:4]:
            todo.append(("work", ("Practice job: %s" if job.is_sample else "Job to quote: %s") % job.title, "%g %s%s" % (
                job.quantity, job.uom, ", quotes close %s" % job.quote_by.strftime("%d %b") if job.quote_by else ""), "/my/jobs/%d" % job.id, "See job"))
        low = self.os_listing_ids.filtered("low")
        if low:
            todo.append(("box", "%d item%s low in stock" % (len(low), "" if len(low) == 1 else "s"), low[0].name, "/my/catalogue", "Update"))
        done = check.section_ids.filtered(lambda s: s.state in ("sent", "ok"))
        pay = self._os_payouts()
        busy = orders.filtered(lambda p: p._os_open_for_shop() and p.receipt_status != "full")
        return {"check": check, "sections": len(SECTIONS), "filled": len(done), "todo": todo[:9], "orders": orders[:8], "busy": len(busy),
                "jobs": len(jobs.filtered(lambda j: not j.is_sample)), "due": pay["sums"]["due"], "paid": pay["sums"]["paid"]}
