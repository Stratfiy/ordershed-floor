# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Shops are paid at milestones, by themselves, when Floor holds the proof.

    1. Order placed         the shop's order is confirmed (and the buyer has paid, for a prepaid order)
    2. Inspection passed    every inspection report on the order says pass
    3. Buyer accepted       the buyer said it arrived, or no complaint within some days of shipping;
                            and the shop's tax invoice is posted and matches

A person is asked only when: something failed or was disputed, the bank account was never checked, or the amount is over
the limit. With RazorpayX keys in Settings the money is sent; without them, due payments wait in a list with a bank file.
"""
import base64
import csv
import io
import logging
import uuid
from datetime import timedelta

import requests
from markupsafe import escape

from odoo import Command, api, fields, models, modules
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
API = "https://api.razorpay.com/v1"
KINDS = [("advance", "Order placed"), ("inspected", "Inspection passed"), ("accepted", "Buyer accepted")]
BAD = ("failed", "reversed", "rejected", "cancelled")


class PayoutStep(models.Model):
    _name = "os.payout.step"
    _description = "Milestone payout"
    _order = "purchase_id desc, id"
    _rec_name = "kind"

    purchase_id = fields.Many2one("purchase.order", "Shop order", required=True, ondelete="cascade", index=True)
    partner_id = fields.Many2one(related="purchase_id.partner_id", store=True)
    company_id = fields.Many2one(related="purchase_id.company_id", store=True)
    currency_id = fields.Many2one(related="purchase_id.currency_id")
    kind = fields.Selection(KINDS, "Milestone", required=True)
    percent = fields.Float("Share (%)")
    amount = fields.Monetary()
    state = fields.Selection([("waiting", "Waiting for proof"), ("hold", "Needs a person"), ("ready", "Due now"), ("sending", "Being sent"),
                              ("paid", "Paid"), ("failed", "Failed")], default="waiting", required=True, index=True)
    why = fields.Char("Why")
    approved_by = fields.Many2one("res.users", readonly=True, copy=False)
    ready_on = fields.Datetime(readonly=True)
    paid_on = fields.Datetime(readonly=True)
    key = fields.Char(default=lambda s: str(uuid.uuid4()), readonly=True, copy=False, help="Sent with every try, so one step is never paid twice.")
    provider_ref = fields.Char(readonly=True, copy=False)
    utr = fields.Char("UTR", copy=False)
    payment_id = fields.Many2one("account.payment", readonly=True, copy=False)

    _one = models.Constraint("UNIQUE(purchase_id, kind)", "Each milestone is paid once.")

    @api.model
    def _soon(self):
        cron = self.env.ref("ordershed_deals.cron_steps", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    @api.model
    def _run(self):
        Step = self.sudo()
        for order in Step.search([("state", "in", ("waiting", "hold", "ready"))]).purchase_id:
            Step._safely(order._os_check_steps, "check of %s" % order.name)
        keys = Step._keys()
        if keys:
            for step in Step.search([("state", "=", "ready")], order="ready_on, id"):
                # two parts, each saved on its own: after "being sent" is saved it is only ever repeated with the same key
                Step._safely(step._begin, "payout %s" % step.id)
                if step.state == "sending":
                    Step._safely(lambda s=step: s._ask_to_pay(keys), "payout %s" % step.id)
            recent = fields.Datetime.now() - timedelta(days=5)  # a bank can still return money for some days
            for step in Step.search(["|", ("state", "=", "sending"), "&", "&", ("state", "=", "paid"), ("provider_ref", "!=", False), ("paid_on", ">", recent)]):
                Step._safely(lambda s=step: s._follow(keys), "status of payout %s" % step.id)

    @api.model
    def _safely(self, work, what):
        try:
            with self.env.cr.savepoint():
                work()
        except Exception as exc:
            _logger.log(logging.WARNING if isinstance(exc, requests.RequestException) else logging.ERROR, "Milestone payouts: %s did not finish (%s)",
                        what, type(exc).__name__, exc_info=not isinstance(exc, requests.RequestException))
        self._keep()

    @api.model
    def _keep(self):
        if not modules.module.current_test:
            self.env.cr.commit()

    # ------------------------------------------------------------ a person's part
    def _accounts_only(self):
        if not self.env.user.has_group("account.group_account_manager"):
            raise UserError("Only an accounts manager can do this.")

    def action_approve(self):
        """A person looked at it and lets it go on. The bank account still has to be a checked one."""
        self._accounts_only()
        for step in self.sudo().filtered(lambda s: s.state == "hold"):
            step.approved_by = self.env.user
            step.purchase_id.message_post(body="%s released the payout \"%s\" (%s)." % (self.env.user.name, dict(KINDS)[step.kind], step.why or ""))
            step.purchase_id._os_check_steps()
        self._soon()

    def action_retry(self):
        self._accounts_only()
        for step in self.sudo().filtered(lambda s: s.state == "failed"):
            step.write({"state": "waiting", "key": str(uuid.uuid4()), "provider_ref": False, "utr": False, "why": False})
            step.purchase_id._os_check_steps()
        self._soon()

    def action_bank_file(self):
        """The due payments chosen in the list, in the same layout as the weekly payout file."""
        self._accounts_only()
        due = self.sudo().filtered(lambda s: s.state == "ready")
        if not due:
            raise UserError("Choose payments that are due now.")
        out = io.StringIO()
        write = csv.writer(out)
        write.writerow(["Beneficiary name", "Account number", "IFSC", "Amount", "Narration", "Email"])
        for s in due:
            bank = s._bank()
            write.writerow([bank.holder_name or s.partner_id.commercial_partner_id.name, bank.account_number, (bank.bank_bic or "").upper(), "%.2f" % s.amount,
                            s._note(), s.partner_id.email or ""])
        file = self.env["ir.attachment"].create({"name": "milestone-payouts-%s.csv" % fields.Date.context_today(self), "raw": out.getvalue().encode(), "mimetype": "text/csv"})
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % file.id, "target": "self"}

    def action_mark_paid(self):
        """After the bank made the transfers from the file."""
        self._accounts_only()
        if self._keys():
            raise UserError("RazorpayX is connected and pays these. Marking them by hand could pay a shop twice.")
        ready = self.sudo().filtered(lambda s: s.state == "ready")
        unsafe = ready.filtered(lambda s: not s._bank().allow_out_payment)
        if unsafe:
            raise UserError("The bank account of %s was changed or never confirmed. Confirm it by phone first." % ", ".join(unsafe.partner_id.mapped("name")))
        for step in ready:
            step._paid()

    def action_paid_by_hand(self):
        """One transfer made at the bank: ask for its reference, so the shop can find the money."""
        self.ensure_one()
        self._accounts_only()
        return {"type": "ir.actions.act_window", "name": "Paid", "res_model": "os.payout.paid", "view_mode": "form", "target": "new", "context": {"default_step_id": self.id}}

    # ------------------------------------------------------------ money
    def _bank(self):
        return self.partner_id.commercial_partner_id.sudo().bank_ids[:1]

    def _note(self):
        return "".join(c if c.isalnum() or c == " " else " " for c in "%s %s" % (self.purchase_id.name, self.kind))[:30]

    @api.model
    def _keys(self):
        icp = self.env["ir.config_parameter"].sudo()
        keys = tuple(icp.get_str("ordershed_deals.razorpayx_" + k) for k in ("key_id", "key_secret", "account"))
        return keys if all(keys) else None

    @api.model
    def _call(self, keys, method, path, body=None, once=None):
        """One call to RazorpayX. Separate so tests can replace it."""
        res = requests.request(method, API + path, auth=keys[:2], json=body, timeout=25, allow_redirects=False,
                               headers={"X-Payout-Idempotency": once} if once else None)
        try:
            return res.status_code, res.json()
        except ValueError:
            return res.status_code, {}

    def _begin(self):
        self.ensure_one()
        self.env.cr.execute("SELECT state FROM os_payout_step WHERE id = %s FOR UPDATE", [self.id])
        if self.env.cr.fetchone()[0] != "ready":
            return
        if self.currency_id.name != "INR":
            self.write({"state": "hold", "why": "Only rupee payments are sent by themselves.", "approved_by": False})
        else:
            self.state = "sending"

    def _ask_to_pay(self, keys):
        """Ask RazorpayX to pay. Safe to repeat: the same key never pays twice."""
        bank, shop = self._bank(), self.partner_id.commercial_partner_id
        if not bank.os_fund_ref:
            status, who = self._call(keys, "POST", "/contacts", {"name": shop.name[:50], "type": "vendor", "reference_id": "shop-%d" % shop.id})
            if status not in (200, 201):
                return self._refused(status, who)
            status, fund = self._call(keys, "POST", "/fund_accounts", {
                "contact_id": who["id"], "account_type": "bank_account",
                "bank_account": {"name": (bank.holder_name or shop.name)[:120], "ifsc": (bank.bank_bic or "").upper(), "account_number": bank.account_number}})
            if status not in (200, 201):
                return self._refused(status, fund)
            bank.sudo().os_fund_ref = fund["id"]
        paise = int(round(self.amount * 100))
        status, out = self._call(keys, "POST", "/payouts", {
            "account_number": keys[2], "fund_account_id": bank.os_fund_ref, "amount": paise, "currency": "INR",
            "mode": "IMPS" if paise <= 50000000 else "RTGS", "purpose": "vendor bill", "queue_if_low_balance": True,
            "reference_id": "step-%d" % self.id, "narration": self._note()}, once=self.key)
        if status not in (200, 201):
            return self._refused(status, out)
        self.provider_ref = out["id"]
        self._status(out)

    def _refused(self, status, out):
        if status >= 500 or status in (408, 409, 429):
            return  # unclear or busy: stays "being sent" and is asked again with the same key
        self._failed(((out or {}).get("error") or {}).get("description") or "RazorpayX answered %s" % status)

    def _follow(self, keys):
        if not self.provider_ref:
            return self._ask_to_pay(keys)
        status, out = self._call(keys, "GET", "/payouts/" + self.provider_ref)
        if status == 200:
            self._status(out)

    def _status(self, out):
        state = out.get("status")
        if state == "processed" and self.state == "sending":
            self.utr = out.get("utr") or self.utr
            self._paid()
        elif state in BAD and self.state in ("sending", "paid"):
            self._failed("The bank transfer was %s" % state, back=self.state == "paid")

    def _failed(self, why, back=False):
        if back:
            self.why = "Money returned by the bank"
        else:
            self.write({"state": "failed", "why": why[:200], "approved_by": False})
        self.purchase_id.activity_schedule(
            "mail.mail_activity_data_todo", user_id=(self.purchase_id.user_id or self.env.ref("base.user_admin")).id,
            summary="Shop payout returned by the bank: undo its payment" if back else "Shop payout failed", note=why)

    def _paid(self):
        self.ensure_one()
        order = self.purchase_id
        journal = self.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", order.company_id.id)], limit=1)
        payment = self.env["account.payment"].create({
            "payment_type": "outbound", "partner_type": "supplier", "partner_id": self.partner_id.commercial_partner_id.id, "amount": self.amount,
            "currency_id": self.currency_id.id, "journal_id": journal.id, "partner_bank_id": self._bank().id,
            "memo": " ".join(filter(None, [self._note(), self.utr]))})
        payment.action_post()
        self.write({"state": "paid", "paid_on": fields.Datetime.now(), "payment_id": payment.id, "why": False})
        order._os_bills()._os_use_advances()
        if self.partner_id.email:
            self.env["akbar.brain"]._mail(self.partner_id.email, "Payment sent for %s" % order.name, (
                "<p>Hello %s,</p><p>We sent %s for %s (%s)%s.</p>") % (
                    escape(self.partner_id.name), self.currency_id.format(self.amount), order.name, dict(KINDS)[self.kind].lower(),
                    ". Bank reference %s" % escape(self.utr) if self.utr else ""))


class PayoutPaid(models.TransientModel):
    _name = "os.payout.paid"
    _description = "Payout made at the bank"

    step_id = fields.Many2one("os.payout.step", required=True, ondelete="cascade")
    amount = fields.Monetary(related="step_id.amount")
    currency_id = fields.Many2one(related="step_id.currency_id")
    partner_id = fields.Many2one(related="step_id.partner_id")
    utr = fields.Char("Bank reference (UTR)", required=True)

    def action_save(self):
        self.ensure_one()
        self.step_id._accounts_only()
        if self.step_id.state != "ready":
            raise UserError("This payout is not waiting to be paid.")
        self.step_id.sudo().utr = self.utr.strip()
        self.step_id.action_mark_paid()
        return {"type": "ir.actions.client", "tag": "soft_reload"}


class PartnerBank(models.Model):
    _inherit = "res.partner.bank"

    os_fund_ref = fields.Char("RazorpayX account", readonly=True, copy=False, groups="account.group_account_manager")

    def write(self, vals):
        """New account details are untrusted until a person checks them again. This is how payment fraud is stopped."""
        details = {"account_number", "bank_bic", "bank_id", "holder_name", "partner_id"} & set(vals)
        for bank in self if details else ():
            if any((bank[f].id if f in ("bank_id", "partner_id") else bank[f] or False) != (vals[f] or False) for f in details if f in bank._fields):
                super(PartnerBank, bank).write({"allow_out_payment": False, "os_fund_ref": False})
        res = super().write(vals)
        if details or vals.get("allow_out_payment") is False:  # at once, not at the next scheduled check
            steps = self.env["os.payout.step"].sudo().search([("state", "=", "ready"), ("partner_id", "child_of", self.partner_id.commercial_partner_id.ids)])
            for order in steps.purchase_id:
                order._os_check_steps()
        return res


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    os_step_ids = fields.One2many("os.payout.step", "purchase_id", "Milestone payouts")

    def _os_bills(self):
        return self.sudo().invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state == "posted")

    def _os_plan_steps(self):
        """Pay this order in milestones instead of an advance and the weekly batch."""
        for po in self.sudo():
            if po.os_step_ids or po.os_advance_payment_id:
                continue
            c = po.company_id
            shares = {"advance": c.os_step_advance, "inspected": c.os_step_inspected}
            shares["accepted"] = 100 - sum(shares.values())
            po.os_advance_percent = 0
            po.os_step_ids = [Command.create({"kind": k, "percent": p}) for k, p in shares.items() if p > 0]

    def _os_buyer_order(self):
        return self.env["os.supplier.job"].sudo().search([("purchase_id", "=", self.id)], limit=1).sale_id

    def _os_check_steps(self):
        """Move each milestone to where the records put it. Sends nothing."""
        self.ensure_one()
        po = self.sudo()
        self.env.cr.execute("SELECT id FROM purchase_order WHERE id = %s FOR UPDATE", [po.id])
        for step in po.os_step_ids.filtered(lambda s: s.state in ("waiting", "hold", "ready")).sorted("id"):
            state, why = po._os_proof(step)
            if state == "ready":
                step.amount = po._os_step_amount(step)
                if step.currency_id.compare_amounts(step.amount, 0) <= 0:
                    state, why = ("hold", "The earlier payments already cover this order.")
                else:
                    state, why = po._os_brakes(step)
            if state == "hold" and step.state != "hold":
                po.activity_schedule("mail.mail_activity_data_todo", user_id=(po.user_id or self.env.ref("base.user_admin")).id,
                                     summary="Shop payout needs you: %s" % dict(KINDS)[step.kind], note=why)
            step.write({"state": state, "why": why, "ready_on": (step.ready_on or fields.Datetime.now()) if state == "ready" else False})

    def _os_proof(self, step):
        """(state, reason) from Floor's own records."""
        po, so = self, self._os_buyer_order()
        if po.state not in ("purchase", "done"):
            return "waiting", "The shop's order is not confirmed" if po.state != "cancel" else "The order was cancelled"
        if so.state == "cancel":
            return "hold", "The buyer's order was cancelled"
        if so and not so._os_money_is_in():
            return "waiting", "The buyer has not paid yet"
        reports = self.env["os.inspection"].sudo().search([("purchase_id", "=", po.id)])
        told = (so.os_update_ids | po.os_update_ids).sorted("id", reverse=True)
        if not step.approved_by:
            if step.kind != "advance" and "fail" in reports.mapped("result"):
                return "hold", "An inspection failed"
            complaint = told.filtered(lambda u: u.step == "problem_buyer")[:1]
            closed = complaint and told.filtered(lambda u: u.id > complaint.id and u.step not in ("problem", "problem_buyer")
                                                 and u.by_id.commercial_partner_id != po.partner_id.commercial_partner_id)
            if complaint and not closed:  # the shop can't close a buyer's complaint by sending an update
                return "hold", "The buyer reported a problem that is still open"
            if told[:1].step == "problem":
                return "hold", "A problem was reported and is still open"
        if step.kind == "advance":
            return "ready", None
        if step.kind == "inspected":
            if not reports or not all(r.result for r in reports):
                return "waiting", "No finished inspection report yet"
            if "conditional" in reports.mapped("result") and not step.approved_by:
                return "hold", "Passed with conditions"
            return "ready", None
        bills = po._os_bills()
        if not bills:
            return "waiting", "The shop's invoice is not posted yet"
        if not all(b.os_match_ok for b in bills):
            return "waiting", "The invoice does not match what arrived"
        today = fields.Date.context_today(self)
        due = min((b.os_pay_by for b in bills if b.os_pay_by), default=None)
        if due and due <= today:
            return "ready", None  # the promised or legal date has come and nobody disputes it
        if so:
            shipped = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state == "done" and p.date_done)
            quiet = shipped and max(shipped.mapped("date_done")) <= fields.Datetime.now() - timedelta(days=po.company_id.os_accept_days)
            if "delivered" not in told.mapped("step") and not quiet and not step.approved_by:
                return "waiting", "The buyer has not accepted yet"
        return "ready", None

    def _os_step_amount(self, step):
        """Earlier steps are shares of the order; the last pays exactly what is left on the shop's invoice."""
        cur = self.currency_id
        others = sum((self.os_step_ids - step).filtered(lambda s: s.state in ("ready", "sending", "paid")).mapped("amount"))
        unposted = sum((self.os_step_ids - step).filtered(lambda s: s.state in ("ready", "sending")).mapped("amount"))
        if step.kind == "accepted":
            return cur.round(sum(self._os_bills().mapped("amount_residual")) - unposted)
        return min(cur.round(self.amount_total * step.percent / 100), cur.round(self.amount_total - others))

    def _os_brakes(self, step):
        bank, c = step._bank(), self.company_id
        if not bank:
            return "hold", "The shop has no bank account in Floor"
        if not bank.allow_out_payment:
            return "hold", "Check the shop's bank account by phone, then switch on \"Send Money\" on it"
        if step.approved_by:
            return "ready", None
        if c.os_auto_limit and step.amount > c.os_auto_limit:
            return "hold", "Above the limit for automatic payouts"
        day = fields.Datetime.now() - timedelta(days=1)
        gone = self.env["os.payout.step"].sudo().search([("company_id", "=", c.id), ("id", "!=", step.id), ("ready_on", ">", day),
                                                         ("state", "in", ("ready", "sending", "paid")), ("approved_by", "=", False)])
        if c.os_auto_day and sum(gone.mapped("amount")) + step.amount > c.os_auto_day:
            return "hold", "Today's limit for automatic payouts is reached"
        return "ready", None


class SupplierQuote(models.Model):
    _inherit = "os.supplier.quote"

    def action_award(self):
        so = self.job_id.sale_id
        if so and not so._os_money_is_in():
            raise UserError("%s is prepaid and the buyer has not paid yet." % so.name)
        res = super().action_award()
        self.job_id.purchase_id._os_plan_steps()
        return res


class AccountMove(models.Model):
    _inherit = "account.move"

    os_payout_state = fields.Selection(selection_add=[("steps", "Paid by milestone")])

    def _compute_os_checks(self):
        super()._compute_os_checks()
        for move in self:  # never in the weekly batch as well
            if move.os_payout_state in ("ready", "hold_2b", "hold_match") and move.invoice_line_ids.purchase_line_id.order_id.os_step_ids:
                move.os_payout_state = "steps"

    def _os_use_advances(self):
        for move in self:
            super(AccountMove, move)._os_use_advances()
            for payment in move.invoice_line_ids.purchase_line_id.order_id.sudo().os_step_ids.payment_id:
                payable = move.line_ids.filtered(lambda l: l.account_id.account_type == "liability_payable" and not l.reconciled)
                lines = payment.move_id.line_ids.filtered(lambda l: l.account_id in payable.account_id and not l.reconciled)
                if lines and payable:
                    (payable | lines).reconcile()


class OrderUpdate(models.Model):
    _inherit = "os.order.update"

    @api.model_create_multi
    def create(self, vals_list):
        self.env["os.payout.step"]._soon()
        return super().create(vals_list)


class Inspection(models.Model):
    _inherit = "os.inspection"

    def write(self, vals):
        if "result" in vals or "line_ids" in vals:
            self.env["os.payout.step"]._soon()
        return super().write(vals)
