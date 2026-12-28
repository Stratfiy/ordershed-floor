# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Offers side by side for the buyer, with the best fit marked and the reason said.

The score is fixed arithmetic on price, date and delivery record. Our own margin is not part of it. Shops are shown as
Supplier A, B, C: buyers do not see who makes the part, and shops do not see who buys it.
"""
from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

SHOWN = 4
ENOUGH = 3  # finished orders before a delivery record is shown
WEIGHT = {"price": 50, "date": 25, "record": 25}


class SupplierJob(models.Model):
    _inherit = "os.supplier.job"

    os_shown = fields.Boolean("Offers shown to the buyer", readonly=True, copy=False, tracking=True)
    os_chosen_id = fields.Many2one("os.supplier.quote", "Buyer's choice", readonly=True, copy=False)
    os_chosen_cost = fields.Float(readonly=True, copy=False)
    os_chosen_days = fields.Integer(readonly=True, copy=False)

    def action_os_show(self):
        for job in self:
            if not job.sale_id or job.sale_id.state not in ("draft", "sent"):
                raise UserError("Set \"For buyer order\" first, on an order that is not confirmed yet.")
            if job.state != "open" or not job.quote_ids.filtered(lambda q: q.state == "sent"):
                raise UserError("There is no open quote to show yet.")
            if not job.sale_id.sudo()._os_gst_set():
                raise UserError("Set the GST rate on the product \"Part made to drawing\" first (Sales Taxes). The buyer pays the total shown, so it must include GST.")
            if job.os_shown:
                continue
            job.sudo().os_shown = True
            so, buyer = job.sale_id.sudo(), job.sale_id.sudo().partner_id
            if buyer.email:
                self.env["akbar.brain"]._mail(buyer.email, "Your offers for %s are ready" % job.title, (
                    "<p>Hello,</p><p>You can now compare offers for your request %s and choose one.</p>"
                    "<p><a href=\"%s/my/offers/%s\">Compare offers</a></p>") % (so.name, so.get_base_url(), so.id))

    def _os_offers(self):
        """[{quote, label, unit, total, days, ready, record, best, why}], best first."""
        self.ensure_one()
        job = self.sudo()
        quotes = job.quote_ids.filtered(lambda q: q.state == "sent" and q.unit_price > 0).sorted("id")
        if not quotes:
            return []
        today = fields.Date.context_today(self)
        cheapest, fastest = min(quotes.mapped("buyer_unit_price")), max(min(quotes.mapped("lead_days")), 1)
        rows = []
        for n, q in enumerate(quotes):
            ready = today + timedelta(days=q.lead_days)
            in_time = not job.needed_by or ready <= job.needed_by
            record = q.supplier_id._os_record()
            score = (WEIGHT["price"] * cheapest / q.buyer_unit_price
                     + WEIGHT["date"] * ((0.5 if in_time else 0) + 0.5 * fastest / max(q.lead_days, 1))
                     + WEIGHT["record"] * record["score"])
            rows.append({"quote": q, "label": "Supplier %s" % (chr(65 + n) if n < 26 else n + 1), "unit": q.buyer_unit_price, "total": q.buyer_total,
                         "days": q.lead_days, "ready": ready, "in_time": in_time, "record": record, "score": score, "best": False, "why": ""})
        tax = job.sale_id._os_part_and_tax()[1] if job.sale_id else self.env["account.tax"]
        for r in rows:
            sums = tax.compute_all(r["unit"], currency=job.currency_id, quantity=job.quantity)
            r["tax"] = sums["total_included"] - sums["total_excluded"]
        rows.sort(key=lambda r: (not r["in_time"], -r["score"], r["quote"].id))  # an offer in time always comes before a late one
        best = rows[0]
        best["best"] = len(rows) > 1
        others = rows[1:]
        why = []
        if best["unit"] == cheapest:
            why.append("lowest price")
        elif others:
            why.append("%.0f%% above the lowest price" % (100 * (best["unit"] / cheapest - 1)))
        if job.needed_by:
            why.append("ready by your date" if best["in_time"] else "no offer meets your date; this one is closest overall")
        if best["days"] == min(quotes.mapped("lead_days")):
            why.append("fastest")
        if best["record"]["known"] and best["record"]["score"] >= max(r["record"]["score"] for r in rows):
            why.append("best delivery record")
        best["why"] = ", ".join(why).capitalize()
        return rows[:SHOWN]


class SupplierQuote(models.Model):
    _inherit = "os.supplier.quote"

    @api.model_create_multi
    def create(self, vals_list):
        quotes = super().create(vals_list)
        for job in quotes.job_id.sudo():
            wanted = job.company_id.os_offers_min
            if (wanted and not job.os_shown and not job.is_sample and job.state == "open" and job.sale_id.state in ("draft", "sent") and job.sale_id._os_gst_set()
                    and len(job.quote_ids.filtered(lambda q: q.state == "sent")) >= wanted):
                job.action_os_show()
        return quotes


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _os_record(self):
        """On time and passed inspection, from our own finished orders with this shop."""
        self.ensure_one()
        orders = self.env["purchase.order"].sudo().search([("partner_id", "child_of", self.commercial_partner_id.id), ("state", "in", ("purchase", "done"))],
                                                          order="id desc", limit=50)
        done = orders.filtered(lambda p: p.picking_ids.filtered(lambda k: k.picking_type_code == "incoming" and k.state == "done"))
        on_time = sum(max(p.picking_ids.filtered(lambda k: k.state == "done" and k.date_done).mapped("date_done")).date() <= p.date_planned.date()
                      for p in done if p.date_planned)
        reports = self.env["os.inspection"].sudo().search([("purchase_id", "in", done.ids), ("result", "!=", False)])
        passed = len(reports.filtered(lambda r: r.result == "pass"))
        n = len(done)
        # a new shop starts in the middle, so one lucky order does not beat a long good record
        score = ((on_time + 2) / (n + 4) + (passed + 2) / (len(reports) + 4)) / 2
        known = n >= ENOUGH
        return {"known": known, "orders": n, "score": score, "on_time": round(100 * on_time / n) if known else None,
                "passed": round(100 * passed / len(reports)) if known and reports else None}


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    os_job_id = fields.Many2one("os.supplier.job", "From offer", copy=False, index="btree_not_null")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _os_part_and_tax(self):
        """The buyer pays the total in full, so GST can never be left out or guessed: it comes from the product, and _os_gst_set() checks it."""
        so = self.sudo()
        part = self.env.ref("ordershed_supplier.product_made_to_drawing").sudo()
        return part, so.fiscal_position_id.map_tax(part.taxes_id.filtered(lambda t: t.company_id == so.company_id))

    def _os_gst_set(self):
        """Has the team set a sales tax on made-to-drawing parts that really adds something? The buyer's tax position may still make it zero."""
        taxes = self.env.ref("ordershed_supplier.product_made_to_drawing").sudo().taxes_id.filtered(lambda t: t.company_id == self.company_id)
        return bool(taxes) and taxes.compute_all(100.0)["total_included"] > 100

    def _os_choose(self, choices):
        """The buyer's pick for each job, {job id: quote id}. Prices come from our records, never from the page."""
        self.ensure_one()
        so = self.sudo()
        if so.state not in ("draft", "sent"):
            raise UserError("This order is already placed.")
        if not so._os_gst_set():
            raise UserError("We need to check the GST on this order first. Please contact us.")
        jobs = so.os_job_ids.filtered(lambda j: j.os_shown and j.state == "open")
        part, tax = so._os_part_and_tax()
        for job in jobs:
            offer = next((o for o in job._os_offers() if o["quote"].id == choices.get(job.id)), None)
            if not offer:
                raise UserError("Please choose an offer for %s." % job.title)
            q = offer["quote"]
            job.write({"os_chosen_id": q.id, "os_chosen_cost": q.unit_price, "os_chosen_days": q.lead_days})
            so.order_line.filtered(lambda l: l.os_job_id == job).unlink()
            so.order_line = [Command.create({
                "product_id": part.id, "os_job_id": job.id, "os_quoted": True, "tax_ids": [Command.set(tax.ids)],
                "name": "%s%s%s" % (job.title, " (%s)" % job.part_number if job.part_number else "", ", %s" % job.material if job.material else ""),
                "product_uom_qty": job.quantity, "price_unit": q.buyer_unit_price})]
        if not jobs:
            raise UserError("There are no open offers on this order.")
        waiting = so.os_job_ids.filtered(lambda j: j.state in ("draft", "open") and not j.os_chosen_id and not j.is_sample)
        if waiting:
            return "Saved. We are still getting offers for %s. You can pay once everything is priced." % ", ".join(waiting.mapped("title"))
        if so.state == "draft":
            so.action_quotation_sent()
        return None
