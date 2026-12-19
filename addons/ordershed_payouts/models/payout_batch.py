import base64
import csv
import io
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class OsPayoutBatch(models.Model):
    """One weekly run of supplier payments: pick the bills that are due and cleared, approve,
    download the bank upload file, pay in the bank, then mark paid with the UTR numbers."""

    _name = "os.payout.batch"
    _description = "Supplier payout batch"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    name = fields.Char(required=True, default=lambda s: "Payouts %s" % fields.Date.context_today(s))
    date = fields.Date("Pay on", required=True, default=fields.Date.context_today)
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    journal_id = fields.Many2one("account.journal", "Pay from", required=True,
                                 domain="[('type', '=', 'bank'), ('company_id', '=', company_id)]",
                                 default=lambda s: s.env["account.journal"].search(
                                     [("type", "=", "bank"), ("company_id", "=", s.env.company.id)], limit=1))
    state = fields.Selection([("draft", "Draft"), ("approved", "Approved"), ("paid", "Paid")],
                             default="draft", required=True, tracking=True)
    line_ids = fields.One2many("os.payout.line", "batch_id", "Bills")
    total = fields.Monetary(compute="_compute_total", store=True)
    approved_by = fields.Many2one("res.users", readonly=True, tracking=True)

    @api.depends("line_ids.amount")
    def _compute_total(self):
        for batch in self:
            batch.total = sum(batch.line_ids.mapped("amount"))

    def action_fill(self):
        """Add every cleared bill that falls due within a week of the pay date (or is already late)."""
        for batch in self:
            batch._check_draft()
            horizon = batch.date + timedelta(days=7)
            bills = self.env["account.move"].search([
                ("move_type", "=", "in_invoice"), ("state", "=", "posted"),
                ("payment_state", "in", ("not_paid", "partial")), ("company_id", "=", batch.company_id.id),
            ])
            taken = self.env["os.payout.line"].search(
                [("batch_id.state", "!=", "paid"), ("move_id", "in", bills.ids)]).move_id
            due = bills.filtered(lambda b: b not in taken and b.os_payout_state == "ready" and (
                (b.os_pay_by and b.os_pay_by <= horizon)
                or (b.invoice_date_due and b.invoice_date_due <= horizon)))
            batch.write({"line_ids": [fields.Command.create({"move_id": b.id, "amount": b.amount_residual})
                                      for b in due.sorted(lambda b: b.os_pay_by or b.invoice_date_due)]})
            # advances on confirmed POs, so the shop can buy material straight away
            pos = self.env["purchase.order"].search([
                ("os_advance_state", "=", "due"), ("company_id", "=", batch.company_id.id)])
            pos -= self.env["os.payout.line"].search(
                [("batch_id.state", "!=", "paid"), ("purchase_id", "in", pos.ids)]).purchase_id
            pos = pos.filtered(lambda po: not po.invoice_ids.filtered(lambda m: m.state == "posted"))
            batch.write({"line_ids": [fields.Command.create({"purchase_id": po.id, "amount": po.os_advance_amount})
                                      for po in pos]})
        return True

    def _check_draft(self):
        if self.state != "draft":
            raise UserError(self.env._("Only a draft batch can be changed."))

    def action_approve(self):
        for batch in self:
            batch._check_draft()
            if not batch.line_ids:
                raise UserError(self.env._("The batch has no bills."))
            if batch.create_uid == self.env.user and not self.env.user.has_group("base.group_system"):
                raise UserError(self.env._("Someone other than the person who made the batch must approve it."))
            missing = batch.line_ids.filtered(lambda l: not l.bank_account_id)
            if missing:
                raise UserError(self.env._("No bank account for: %s", ", ".join(missing.partner_id.mapped("name"))))
            batch.write({"state": "approved", "approved_by": self.env.user.id})
        return True

    def _bank_file_rows(self):
        self.ensure_one()
        rows = [["Beneficiary name", "Account number", "IFSC", "Amount", "Narration", "Email"]]
        for line in self.line_ids:
            bank = line.bank_account_id
            rows.append([bank.holder_name or line.partner_id.name, bank.account_number, (bank.bank_bic or "").upper(),
                         "%.2f" % line.amount, line.reference[:30], line.partner_id.email or ""])
        return rows

    def action_download_file(self):
        """CSV in the column order most Indian banks' bulk NEFT/RTGS upload accepts; adjust per bank."""
        self.ensure_one()
        if self.state == "draft":
            raise UserError(self.env._("Approve the batch first."))
        out = io.StringIO()
        csv.writer(out).writerows(self._bank_file_rows())
        attachment = self.env["ir.attachment"].create({
            "name": "%s.csv" % self.name.replace(" ", "_"), "res_model": self._name, "res_id": self.id,
            "datas": base64.b64encode(out.getvalue().encode()), "mimetype": "text/csv",
        })
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % attachment.id, "target": "self"}

    def action_mark_paid(self):
        """After the bank has paid: register each payment, then email the shop a payment advice."""
        template = self.env.ref("ordershed_payouts.mail_payment_advice")
        for batch in self:
            if batch.state != "approved":
                raise UserError(self.env._("Approve the batch first."))
            for line in batch.line_ids:
                if line.purchase_id:
                    line._os_pay_advance()
                    template.send_mail(line.id, email_layout_xmlid="mail.mail_notification_light")
                    continue
                wizard = self.env["account.payment.register"].with_context(
                    active_model="account.move", active_ids=line.move_id.ids).create({
                        "journal_id": batch.journal_id.id, "payment_date": batch.date, "amount": line.amount,
                        "partner_bank_id": line.bank_account_id.id,
                        "communication": " ".join(filter(None, [line.move_id.ref or line.move_id.name, line.utr])),
                    })
                line.payment_id = wizard._create_payments()[:1]
                template.send_mail(line.id, email_layout_xmlid="mail.mail_notification_light")
            batch.state = "paid"
        return True


class OsPayoutLine(models.Model):
    _name = "os.payout.line"
    _description = "Bill in a payout batch"

    batch_id = fields.Many2one("os.payout.batch", required=True, ondelete="cascade", index=True)
    move_id = fields.Many2one("account.move", "Bill",
                              domain="[('move_type', '=', 'in_invoice'), ('state', '=', 'posted')]")
    purchase_id = fields.Many2one("purchase.order", "Advance for PO",
                                  domain="[('os_advance_state', '=', 'due')]")
    partner_id = fields.Many2one("res.partner", "Supplier", compute="_compute_partner", store=True)
    reference = fields.Char(compute="_compute_partner")
    currency_id = fields.Many2one(related="batch_id.currency_id")
    amount = fields.Monetary(required=True)
    pay_by = fields.Date(related="move_id.os_pay_by")
    due = fields.Date(related="move_id.invoice_date_due", string="Due (terms)")
    bank_account_id = fields.Many2one("res.partner.bank", compute="_compute_bank", store=True, readonly=False)
    utr = fields.Char("UTR", help="The bank's reference for the transfer, from the bank statement.")
    payment_id = fields.Many2one("account.payment", readonly=True)

    _bill_or_advance = models.Constraint(
        "CHECK((move_id IS NULL) != (purchase_id IS NULL))", "Each line pays either a bill or a PO advance.")

    @api.depends("move_id", "purchase_id")
    def _compute_partner(self):
        for line in self:
            line.partner_id = line.move_id.commercial_partner_id or line.purchase_id.partner_id.commercial_partner_id
            line.reference = (line.move_id.ref or line.move_id.name) if line.move_id else \
                ("Advance %s" % (line.purchase_id.partner_ref or line.purchase_id.name) if line.purchase_id else "")

    @api.depends("move_id", "purchase_id")
    def _compute_bank(self):
        for line in self:
            line.bank_account_id = line.move_id.partner_bank_id or line.partner_id.bank_ids[:1]

    def _os_pay_advance(self):
        self.ensure_one()
        po = self.purchase_id
        payment = self.env["account.payment"].create({
            "payment_type": "outbound", "partner_type": "supplier", "partner_id": self.partner_id.id,
            "amount": self.amount, "date": self.batch_id.date, "journal_id": self.batch_id.journal_id.id,
            "partner_bank_id": self.bank_account_id.id,
            "memo": " ".join(filter(None, [self.reference, self.utr])),
        })
        payment.action_post()
        self.payment_id = payment
        po.os_advance_payment_id = payment
