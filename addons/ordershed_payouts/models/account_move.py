from datetime import timedelta

from odoo import api, fields, models

MSE = ("micro", "small")


class AccountMove(models.Model):
    _inherit = "account.move"

    # ---------- supplier side: when must we pay, and may we pay yet
    os_msme_type = fields.Selection(related="commercial_partner_id.l10n_in_pan_entity_id.msme_type", string="MSME")
    os_accepted_date = fields.Date(
        "Goods accepted on", copy=False,
        help="The day the goods passed our inspection. The MSME payment clock starts here. "
             "Filled from the last receipt of the purchase order when the bill is posted.",
    )
    os_pay_by = fields.Date(
        "Pay by", compute="_compute_os_pay_by", store=True,
        help="Our promise (company setting, 30 days by default) after the goods pass inspection, or the "
             "legal limit for micro and small enterprises if sooner: 45 days with signed terms, 15 without.",
    )
    os_match_ok = fields.Boolean("PO, receipt and bill match", compute="_compute_os_checks")
    os_in_2b = fields.Boolean("In our GSTR-2B", compute="_compute_os_checks")
    os_payout_state = fields.Selection(
        [("ready", "Ready to pay"), ("hold_match", "On hold: bill does not match"),
         ("hold_2b", "On hold: not in GSTR-2B"), ("paid", "Paid"), ("na", "-")],
        string="Payout", compute="_compute_os_checks",
    )
    # ---------- buyer side: reminders already sent ("-7,0,7")
    os_reminders_sent = fields.Char(copy=False)

    @api.depends("os_accepted_date", "invoice_date", "os_msme_type", "commercial_partner_id.os_written_terms",
                 "company_id.os_payout_days")
    def _compute_os_pay_by(self):
        for move in self:
            start = move.os_accepted_date or move.invoice_date
            if move.move_type != "in_invoice" or not start:
                move.os_pay_by = False
                continue
            days = move.company_id.os_payout_days or 30
            if move.os_msme_type in MSE:
                days = min(days, 45 if move.commercial_partner_id.os_written_terms else 15)
            move.os_pay_by = start + timedelta(days=days)

    def _os_bill_matches(self):
        """Every billed purchase line is covered by what we received (and accepted)."""
        self.ensure_one()
        for line in self.invoice_line_ids.filtered("purchase_line_id"):
            pol = line.purchase_line_id
            billed_elsewhere = sum(
                pol.invoice_lines.filtered(lambda l: l.move_id != self and l.move_id.state == "posted"
                                           and l.move_id.move_type == "in_invoice").mapped("quantity"))
            if line.product_uom_id.compare(line.quantity + billed_elsewhere, pol.qty_received) > 0:
                return False
        return True

    def _os_bill_in_2b(self):
        self.ensure_one()
        return bool(self.env["floor.gst.match.line"].sudo().search_count(
            [("move_id", "=", self.id), ("status", "=", "matched")], limit=1))

    @api.depends("state", "payment_state", "invoice_line_ids.quantity", "os_msme_type")
    def _compute_os_checks(self):
        for move in self:
            if move.move_type != "in_invoice" or move.state != "posted":
                move.os_match_ok = move.os_in_2b = False
                move.os_payout_state = "na"
                continue
            move.os_match_ok = move._os_bill_matches()
            move.os_in_2b = move._os_bill_in_2b()
            if move.payment_state in ("paid", "in_payment"):
                move.os_payout_state = "paid"
            elif not move.os_match_ok:
                move.os_payout_state = "hold_match"
            elif not move.os_in_2b and move.os_msme_type not in MSE:
                # MSME shops are paid on time by law; only their input credit waits for 2B
                move.os_payout_state = "hold_2b"
            else:
                move.os_payout_state = "ready"

    def _post(self, soft=True):
        posted = super()._post(soft)
        for move in posted.filtered(lambda m: m.move_type == "in_invoice" and not m.os_accepted_date):
            pickings = move.invoice_line_ids.purchase_line_id.order_id.picking_ids.filtered(
                lambda p: p.state == "done" and p.picking_type_code == "incoming")
            move.os_accepted_date = (max(pickings.mapped("date_done")).date() if pickings
                                     else move.invoice_date)
        return posted

    # ---------- buyer reminders: 7 days before, on, and 7 days after the due date
    @api.model
    def _cron_os_payment_reminders(self):
        today = fields.Date.context_today(self)
        template = self.env.ref("ordershed_payouts.mail_payment_reminder")
        invoices = self.search([
            ("move_type", "=", "out_invoice"), ("state", "=", "posted"),
            ("payment_state", "in", ("not_paid", "partial")), ("invoice_date_due", "!=", False),
            ("invoice_date_due", ">=", today - timedelta(days=7)),
            ("invoice_date_due", "<=", today + timedelta(days=7)),
        ])
        for inv in invoices:
            offset = (today - inv.invoice_date_due).days
            step = 7 if offset >= 7 else (0 if offset >= 0 else (-7 if offset == -7 else None))
            sent = set(filter(None, (inv.os_reminders_sent or "").split(",")))
            if step is None or str(step) in sent:
                continue
            template.with_context(os_reminder_step=step).send_mail(inv.id, email_layout_xmlid="mail.mail_notification_light")
            sent.add(str(step))
            inv.os_reminders_sent = ",".join(sorted(sent, key=int))
        return True
