# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The shop's order: accept or decline, stage updates, certificates and photos. The payout milestones read the same records."""
from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.ordershed_akbar.models.order_path import SHOP_STEPS

FILES = [("material", "Material test certificate"), ("inspection", "Inspection report"), ("test", "Other test report"),
         ("coc", "Certificate of conformance"), ("photo", "Photo"), ("other", "Other document")]
STAGES = [(k, lab) for k, lab, _s in SHOP_STEPS if k not in ("sent", "problem")]


class VendorFile(models.Model):
    _name = "os.vendor.file"
    _description = "Certificate or photo from the shop"
    _order = "id"

    purchase_id = fields.Many2one("purchase.order", "Shop order", required=True, ondelete="cascade", index=True)
    supplier_id = fields.Many2one(related="purchase_id.partner_id", store=True)
    kind = fields.Selection(FILES, required=True)
    name = fields.Char("File name", required=True)
    file = fields.Binary(attachment=True, required=True)
    ref = fields.Char("Heat, lot or report no.")
    state = fields.Selection([("sent", "To check"), ("ok", "Accepted"), ("fix", "Send again")], default="sent", required=True, index=True)
    note = fields.Char("What is wrong")
    shared = fields.Boolean("Shown to the buyer", help="Switch on only when the file does not name the shop.")

    def action_ok(self):
        self.write({"state": "ok", "note": False})

    def action_fix(self):
        for f in self:
            if not f.note:
                raise UserError("Write what is wrong first, in \"What is wrong\".")
            f.write({"state": "fix", "shared": False})
            f.purchase_id.partner_id.commercial_partner_id._os_tell("%s: please send a file again" % f.purchase_id.name, "<p>%s: %s</p>" % (
                escape(dict(FILES)[f.kind]), escape(f.note)), "/my/supply/%d" % f.purchase_id.id, "Open the order")

    def action_share(self):
        for f in self:
            if f.state != "ok":
                raise UserError("Accept the file before showing it to the buyer.")
            f.shared = not f.shared


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    os_answer = fields.Selection([("waiting", "Waiting for the shop"), ("accepted", "Accepted"), ("declined", "Declined")], "Shop's answer", copy=False, tracking=True, index=True)
    os_answered_on = fields.Datetime(readonly=True, copy=False)
    os_promised = fields.Date("Shop promised", copy=False, tracking=True)
    os_decline_why = fields.Char("Why declined", copy=False)
    os_file_ids = fields.One2many("os.vendor.file", "purchase_id", "Certificates and photos")
    os_need_material = fields.Boolean("Material certificate needed")
    os_need_report = fields.Boolean("Inspection report needed")

    def write(self, vals):
        before = {po.id: po.state for po in self} if vals.get("state") == "purchase" else {}
        res = super().write(vals)
        if before and self.env["res.users"]._os_vendor_on():
            for po in self.filtered(lambda p: before[p.id] != "purchase" and not p.os_answer and p.partner_id.commercial_partner_id.sudo().os_supplier_type):
                po.sudo().os_answer = "waiting"
                po.partner_id.commercial_partner_id.sudo()._os_tell("New order %s" % po.name, "<p>You have a new order for %s. Please accept it, or tell us if you can't take it.</p>" % (
                    escape(po.currency_id.format(po.amount_total))), "/my/supply/%d" % po.id, "Open the order")
        return res

    # ------------------------------------------------------------ the shop's side
    def _os_todo(self, summary, note=""):
        self.activity_schedule("mail.mail_activity_data_todo", user_id=(self.user_id or self.env.ref("base.user_admin")).id, summary=summary, note=note)

    def _os_accept(self, day, who):
        self.ensure_one()
        if self.os_answer != "waiting" or self.state != "purchase":
            raise UserError("This order was already answered.")
        if not day or day < fields.Date.context_today(self):
            raise UserError("Please choose the day you will send the parts.")
        self.write({"os_answer": "accepted", "os_answered_on": fields.Datetime.now(), "os_promised": day})
        self.message_post(body="%s accepted the order and promised %s." % (who.name, day.strftime("%d %b %Y")), author_id=who.id)
        if self.date_planned and day > self.date_planned.date():
            self._os_todo("Shop promised a later date", "Asked for %s, promised %s." % (self.date_planned.date(), day))
        self.env["os.payout.step"]._soon()

    def _os_decline(self, why, who):
        self.ensure_one()
        if self.os_answer != "waiting" or self.state != "purchase":
            raise UserError("This order was already answered.")
        if not why:
            raise UserError("Please tell us why, so we send you better jobs.")
        self.write({"os_answer": "declined", "os_answered_on": fields.Datetime.now(), "os_decline_why": why[:300]})
        self.message_post(body="%s declined the order: %s" % (who.name, why[:300]), author_id=who.id)
        self._os_todo("Shop declined: find another shop", why[:300])
        self._os_return_stock()

    def action_os_next_shop(self):
        """After a decline: close this order and open the job again, with the other shops' prices still there."""
        self.ensure_one()
        if self.os_answer != "declined":
            raise UserError("Only a declined order can go to another shop.")
        job = self.env["os.supplier.job"].search([("purchase_id", "=", self.id)], limit=1)
        if not job:
            raise UserError("This order did not come from a job. Create a new order for another shop.")
        if self.state != "cancel":
            self.button_cancel()
        job.awarded_quote_id.state = "lost"
        (job.quote_ids - job.awarded_quote_id).filtered(lambda q: q.state == "lost").state = "sent"
        job.write({"state": "open", "awarded_quote_id": False, "purchase_id": False})
        job.message_post(body="%s declined %s. The job is open again." % (self.partner_id.name, self.name))
        return {"type": "ir.actions.act_window", "res_model": "os.supplier.job", "res_id": job.id, "view_mode": "form"}

    def _os_return_stock(self):
        """A declined catalogue order gives its pieces back to the shop's stock."""
        Listing = self.env["os.seller.listing"].sudo()
        for line in self.order_line.filtered("product_id"):
            item = Listing.search([("product_tmpl_id", "=", line.product_id.product_tmpl_id.id), ("seller_id", "=", self.partner_id.commercial_partner_id.id)], limit=1)
            if item:
                item._stock_change("returned", line.product_qty, "OrderShed", self.name)

    def _os_open_for_shop(self):
        return self.state == "purchase" and self.os_answer == "accepted"

    def _os_update(self, step, note, expected, who):
        """One stage update from the shop, seen by our team and, as a step only, by the buyer."""
        self.ensure_one()
        label = {k: lab for k, lab, _s in SHOP_STEPS}.get(step)
        if not label or not self._os_open_for_shop():
            raise UserError("This order can't be updated now.")
        if step == "problem" and not note:
            raise UserError("Please say what the problem is.")
        self.env["os.order.update"].sudo().create({"purchase_id": self.id, "step": step, "note": note or False, "expected": expected or False, "by_id": who.id})
        if expected:
            self.os_promised = expected
        self.message_post(body=Markup("<b>Shop update: %s</b>%s%s") % (
            label, Markup("<br/>New date: %s") % expected if expected else "", Markup("<br/>%s") % note if note else ""),
            author_id=who.id, message_type="comment", subtype_xmlid="mail.mt_note")
        if step == "problem" or expected:
            self._os_todo("Shop reports a problem or new date", note or str(expected))
            for so in self._os_for_buyers():
                so.activity_schedule("mail.mail_activity_data_todo", user_id=(so.user_id or self.env.ref("base.user_admin")).id,
                                     summary="Shop reports a problem or new date: check the buyer's date", note="%s: %s" % (self.name, label))

    def _os_for_buyers(self):
        """The buyer orders behind this shop order. For our team only."""
        SO = self.env["sale.order"].sudo()
        jobs = self.env["os.supplier.job"].sudo().search([("purchase_id", "=", self.id)])
        return jobs.sale_id | SO.search([("name", "in", (self.origin or "").replace(",", " ").split())])

    def _os_missing_files(self):
        """Certificates this order needs that the shop has not sent, or has to send again."""
        have = set(self.os_file_ids.filtered(lambda f: f.state != "fix").mapped("kind"))
        need = [k for k, on in (("material", self.os_need_material), ("inspection", self.os_need_report)) if on]
        return [dict(FILES)[k] for k in need if k not in have]

    def _os_stage(self):
        """[(key, label, state)] for the bar on the shop's order page."""
        self.ensure_one()
        po = self.sudo()
        told = set(po.os_update_ids.mapped("step"))
        ships = po.os_shipment_ids.filtered(lambda s: s.state != "cancel")
        received = po.receipt_status == "full"
        steps = po.os_step_ids
        bills = po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state == "posted")
        paid = (steps and all(s.state == "paid" for s in steps)) or (not steps and bills and all(b.payment_state in ("paid", "in_payment") for b in bills))
        reached = [("accept", "Accepted", po.os_answer == "accepted"), ("make", "Making", bool(told & {"made", "testing"})),
                   ("files", "Tested", not po._os_missing_files() and bool(po.os_file_ids.filtered(lambda f: f.kind != "photo") or told & {"made", "testing"})),
                   ("ship", "Shipped", bool(ships.filtered(lambda s: s.state != "packed")) or "sent" in told or received),
                   ("got", "Received", received), ("paid", "Paid", bool(paid))]
        last = max([n for n, r in enumerate(reached) if r[2]], default=-1)
        return [(k, lab, "done" if n <= last else "now" if n == last + 1 else "next") for n, (k, lab, _r) in enumerate(reached)]

    def _os_one_at_a_time(self):
        """Two clicks at the same moment: the second one waits, then starts again and sees what the first one did."""
        self.env.cr.execute("UPDATE purchase_order SET write_date = write_date WHERE id IN %s", [tuple(self.ids)])

    def _os_stage_word(self):
        """Where the order is now, in two words, for lists."""
        now = next((k for k, _l, state in self._os_stage() if state == "now"), None)
        return {"accept": "New", "make": "Making", "files": "Testing", "ship": "Ready to ship", "got": "On the way", "paid": "Being paid"}.get(now, "Paid")

    @api.depends("os_answer")
    def _compute_os_advance(self):
        """No advance before the shop has said yes."""
        super()._compute_os_advance()
        for po in self:
            if po.os_advance_state == "due" and po.os_answer in ("waiting", "declined"):
                po.os_advance_state = "none"

    def _os_proof(self, step):
        if self.os_answer and self.os_answer != "accepted" and not step.approved_by:
            return "waiting", "The shop has not accepted the order" if self.os_answer == "waiting" else "The shop declined the order"
        return super()._os_proof(step)


class PayoutBatch(models.Model):
    _inherit = "os.payout.batch"

    def action_approve(self):
        """Money goes only to accounts a person confirmed by phone."""
        if self.env["res.users"]._os_vendor_on():
            open_accounts = self.line_ids.filtered(lambda l: l.partner_id.sudo().os_check_ids and l.bank_account_id and not l.bank_account_id.sudo().allow_out_payment)
            if open_accounts:
                raise UserError("Confirm the bank account by phone first for: %s." % ", ".join(open_accounts.partner_id.mapped("name")))
        return super().action_approve()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def os_portal_documents(self):
        """The shop's certificates join the buyer's documents once our team accepted them and switched them on."""
        docs = super().os_portal_documents()
        for f in self.os_shop_orders().sudo().os_file_ids.filtered(lambda f: f.shared and f.state == "ok"):
            docs.append({"kind": "file", "label": dict(FILES)[f.kind], "report": None, "res_id": f.id, "ref": f.ref or "",
                         "url": "/my/orders/%s/documents/file/%s?access_token=%s" % (self.id, f.id, self._portal_ensure_token())})
        return docs

    def _os_buyer_says(self, step, note, who):
        """The buyer says the parts arrived, or that something is wrong."""
        self.ensure_one()
        key = self.os_path()["key"]
        if self.state != "sale" or step not in ("delivered", "problem_buyer"):
            raise UserError("This order can't be updated now.")
        if step == "delivered" and key not in ("shipped",):
            raise UserError("This order is not marked as shipped yet." if key not in ("delivered", "invoiced", "closed") else "You already told us. Thank you.")
        if step == "problem_buyer" and not note:
            raise UserError("Please say what is wrong.")
        self.env["os.order.update"].sudo().create({"sale_id": self.id, "step": step, "note": note or False, "by_id": who.id})
        if step == "problem_buyer":
            self.activity_schedule("mail.mail_activity_data_todo", user_id=(self.user_id or self.env.ref("base.user_admin")).id, summary="Buyer reports a problem", note=note)
        self.message_post(body=Markup("<b>Buyer: %s</b>%s") % ("parts arrived" if step == "delivered" else "problem", Markup("<br/>%s") % note if note else ""),
                          author_id=who.id, message_type="comment", subtype_xmlid="mail.mt_note")
