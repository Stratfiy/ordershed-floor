# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Prepaid orders: nothing is ordered from a shop until the buyer's money is recorded."""
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _inherit = "res.company"

    os_prepaid = fields.Boolean("Buyers pay before work starts", help="For orders sent on the portal. Buyers with approved terms keep them.")
    os_step_advance = fields.Float("To the shop when the order is placed (%)", default=30.0)
    os_step_inspected = fields.Float("When our inspection passes (%)", default=40.0, help="The rest is paid when the buyer accepts.")
    os_accept_days = fields.Integer("Accepted if no complaint within (days)", default=5)
    os_auto_limit = fields.Float("Largest automatic payout", default=200000.0, help="Above this, a person approves the payment.")
    os_auto_day = fields.Float("Automatic payouts in one day", default=1000000.0)
    os_offers_min = fields.Integer("Show offers to the buyer by itself at", help="Number of supplier quotes. 0: the team presses the button.")

    @api.constrains("os_step_advance", "os_step_inspected")
    def _check_steps(self):
        for c in self:
            if c.os_step_advance < 0 or c.os_step_inspected < 0 or c.os_step_advance + c.os_step_inspected > 100:
                raise UserError("The milestone shares must be between 0 and 100 together.")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_prepaid = fields.Boolean("Prepaid", copy=False, help="The shop's order is placed only after the full amount is received.")
    os_money_on = fields.Datetime("Bank transfer received", readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        for so in orders.filtered(lambda o: o.os_from_portal and o.company_id.os_prepaid):
            if not so.partner_id.sudo().commercial_partner_id.os_terms_approved:
                so.write({"os_prepaid": True, "prepayment_percent": 1.0})
        return orders

    def _os_money_is_in(self):
        self.ensure_one()
        so = self.sudo()
        return not so.os_prepaid or bool(so.os_money_on) or (
            so.amount_total > 0 and so.currency_id.compare_amounts(so.amount_paid, so.amount_total) >= 0)

    def action_os_money_received(self):
        """A bank transfer seen on the statement. Online payments are recorded by themselves."""
        if not self.env.user.has_group("account.group_account_invoice"):
            raise UserError("Only the accounts team can record money received.")
        for so in self:
            if so.state not in ("draft", "sent") or not so.amount_total:
                raise UserError("Send the quote with a price first.")
            so.os_money_on = fields.Datetime.now()
            so.message_post(body="Bank transfer of %s recorded by %s." % (so.currency_id.format(so.amount_total), self.env.user.name))
            so.action_confirm()

    def action_confirm(self):
        for so in self:
            if not so._os_money_is_in():
                raise UserError("%s is prepaid. It is confirmed when the buyer pays, or when accounts press \"Money received\"." % so.name)
        res = super().action_confirm()
        self.filtered(lambda o: o.state == "sale")._os_start_work()
        return res

    def _os_ask_approval(self, po):
        """True when our own approval rules cover this shop order: it waits for the approver, who then confirms it."""
        if not (hasattr(po, "request_validation") and po.need_validation):
            return False
        po.request_validation()
        self.activity_schedule("mail.mail_activity_data_todo", user_id=(self.user_id or self.env.ref("base.user_admin")).id,
                               summary="Approve and confirm %s" % po.name, note="The buyer has paid. The shop starts when this order is approved and confirmed.")
        return True

    def _os_start_work(self):
        """Give the work to the shops the buyer chose, and place their orders."""
        for so in self.sudo():
            for job in so.os_job_ids.filtered(lambda j: j.os_chosen_id and j.state == "open"):
                try:
                    with self.env.cr.savepoint():
                        if job.os_chosen_id.unit_price != job.os_chosen_cost or job.os_chosen_id.lead_days != job.os_chosen_days:
                            raise UserError("The shop changed its quote after the buyer chose it.")
                        job.os_chosen_id.action_award()
                        if not so._os_ask_approval(job.purchase_id):
                            job.purchase_id.button_confirm()
                except Exception as exc:
                    if not isinstance(exc, UserError):
                        _logger.exception("Could not place %s", job.name)
                    so.activity_schedule("mail.mail_activity_data_todo", user_id=(so.user_id or self.env.ref("base.user_admin")).id,
                                         summary="Place %s by hand" % job.name,
                                         note=str(exc) if isinstance(exc, UserError) else "It could not be placed by itself. See the server log.")
        self.env["os.payout.step"]._soon()
