# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Work an agent prepared for our team.

`_wanted()` in rules.py says, from Floor's own records, what should be done right now. This file turns that into drafts, once each:
* a draft that is no longer needed (the shop answered meanwhile) closes by itself,
* a person can change the words and the shops, then approves or skips,
* just before sending, the rule is checked again, so nobody is chased for something they already did.
Only shop reminders may go out without a person, and only when that switch is on, on working days, 9 to 18.
"""
import logging
from datetime import timedelta

import pytz
from markupsafe import Markup, escape

from odoo import api, fields, models, modules
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)
AGENTS = [("request", "Request agent"), ("price", "Price agent"), ("chase", "Chasing agent"), ("buyer", "Buyer agent")]
KINDS = [
    ("lines", "Check the lines read from a request"), ("question", "Ask the buyer what is missing"),
    ("ask_prices", "Ask shops for prices"), ("remind_price", "Remind shops to quote"), ("show_offers", "Show the offers to the buyer"),
    ("chase_accept", "Ask the shop to accept the order"), ("chase_late", "Ask why the order is late"), ("chase_files", "Ask for certificates"),
    ("chase_update", "Ask for an update"), ("call_shop", "Call the shop"),
    ("tell_late", "Tell the buyer about a new date"), ("quote_followup", "Follow up a quote"), ("pay_followup", "Remind the buyer to pay"),
]
SELF_SEND = ("remind_price", "chase_accept", "chase_late", "chase_files", "chase_update")
BUTTON = {"lines": "Add these lines", "show_offers": "Show the offers", "call_shop": "Called, done"}


class Work(models.Model):
    _name = "os.work"
    _description = "Agent work"
    _order = "urgent desc, id desc"
    _rec_name = "title"

    agent = fields.Selection(AGENTS, required=True, readonly=True)
    kind = fields.Selection(KINDS, "Task", required=True, readonly=True)
    key = fields.Char(required=True, readonly=True, index=True)
    title = fields.Char(required=True, readonly=True)
    why = fields.Text("Why", readonly=True)
    urgent = fields.Boolean(readonly=True)
    state = fields.Selection([("waiting", "Waiting for you"), ("done", "Done"), ("skipped", "Skipped"), ("gone", "No longer needed"), ("failed", "Not sent")],
                             default="waiting", required=True, readonly=True, index=True)
    sale_id = fields.Many2one("sale.order", "Buyer order", readonly=True, ondelete="cascade", index=True)
    job_id = fields.Many2one("os.supplier.job", "Job", readonly=True, ondelete="cascade", index=True)
    purchase_id = fields.Many2one("purchase.order", "Shop order", readonly=True, ondelete="cascade", index=True)
    shop_ids = fields.Many2many("res.partner", string="Shops", domain=[("os_supplier_type", "!=", False), ("parent_id", "=", False), ("os_trust", "in", ("verified", "trusted"))])
    partner_id = fields.Many2one("res.partner", "To", readonly=True)
    phone = fields.Char(related="partner_id.phone")
    subject = fields.Char()
    body = fields.Text("Message")
    path = fields.Char(readonly=True)
    link_text = fields.Char(readonly=True)
    line_ids = fields.One2many("os.work.line", "work_id", "Lines")
    read_by = fields.Selection([("rules", "Fixed rules"), ("ai", "AI model")], "Read by", readonly=True)
    decided_on = fields.Datetime(readonly=True)
    decided_by = fields.Char("By", readonly=True)
    result = fields.Char(readonly=True)

    _once = models.Constraint("UNIQUE(key)", "This work was already prepared.")

    # ------------------------------------------------------------ switches
    @api.model
    def _on(self, name):
        return self.env["akbar.brain"]._on("ordershed_crew." + name)

    # ------------------------------------------------------------ looking
    @api.model
    def _look_for_work(self):
        """Every half hour. One bad record never stops the others."""
        Work = self.sudo()
        for agent, label in AGENTS:
            if not Work._on(agent):
                continue
            try:
                with self.env.cr.savepoint():
                    Work._draft(agent)
            except Exception:
                _logger.exception("%s did not finish", label)
            if not modules.module.current_test:
                self.env.cr.commit()
        Work._send_alone()

    @api.model
    def _draft(self, agent):
        wanted = getattr(self, "_wanted_" + agent)()
        self.search([("agent", "=", agent), ("state", "=", "waiting"), ("key", "not in", list(wanted))]).write({"state": "gone", "decided_on": fields.Datetime.now()})
        have = set(self.search([("key", "in", list(wanted))]).mapped("key"))
        for key, make in wanted.items():
            if key in have:
                continue
            try:
                with self.env.cr.savepoint():
                    self.create(dict(make(), agent=agent, key=key))
            except Exception:
                _logger.exception("Agent work %s could not be prepared", key)

    @api.model
    def _tried(self, kind, field, record, since=None):
        """Answers a person gave to this kind of work on this record: (how many, when the last one was)."""
        done = self.search([("kind", "=", kind), (field, "=", record.id), ("state", "in", ("done", "skipped"))] + ([("decided_on", ">", since)] if since else []))
        return len(done), max(done.mapped("decided_on"), default=None)

    # ------------------------------------------------------------ the person's answer
    def _may(self):
        user = self.env.user
        if not (user._is_superuser() or user.has_group("purchase.group_purchase_user") or user.has_group("sales_team.group_sale_salesman")):
            raise AccessError("Only the sales or purchase team can do this.")

    def action_approve(self):
        self._may()
        for work in self:
            work._approve(self.env.user.name)
        return {"type": "ir.actions.client", "tag": "soft_reload"} if len(self) > 1 else self.sudo()._after()

    def action_skip(self):
        self._may()
        for work in self.sudo().filtered(lambda w: w.state == "waiting"):
            work._lock()
            work.write({"state": "skipped", "decided_on": fields.Datetime.now(), "decided_by": self.env.user.name})
        return {"type": "ir.actions.client", "tag": "soft_reload"}

    def _lock(self):
        self.ensure_one()
        self.env.cr.execute("SELECT state FROM os_work WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(["state"])
        if self.state != "waiting":
            raise UserError("\"%s\" was already handled." % self.title)

    def _approve(self, who):
        self.ensure_one()
        work = self.sudo()
        work._lock()
        if work.key not in getattr(work, "_wanted_" + work.agent)():
            work.write({"state": "gone", "decided_on": fields.Datetime.now()})
            return
        result = getattr(work, "_do_" + work.kind, work._do_send)()
        work.write({"state": "done", "decided_on": fields.Datetime.now(), "decided_by": who, "result": result})

    def _after(self):
        if self.kind == "lines" and self.state == "done" and self.sale_id:
            return {"type": "ir.actions.act_window", "res_model": "sale.order", "res_id": self.sale_id.id, "view_mode": "form"}
        return {"type": "ir.actions.client", "tag": "soft_reload"}

    # ------------------------------------------------------------ sending
    def _letter(self, to):
        """The words a person saw, plain text only, and one button."""
        text = Markup("").join(Markup("<p>%s</p>") % Markup("<br/>").join(escape(row) for row in part.split("\n")) for part in (self.body or "").strip().split("\n\n"))
        link = Markup('<p><a href="%s%s">%s</a></p>') % (self.get_base_url(), self.path, self.link_text or "Open") if self.path else ""
        return Markup("<p>Hello%s,</p>%s%s") % (" " + to.name.split()[0] if to.name and not to.is_company else "", text, link)

    def _mail(self, partners):
        if not (self.subject or "").strip() or not (self.body or "").strip():
            raise UserError("Write a subject and a message first.")
        sent = [p.name for p in partners if p.email and self.env["akbar.brain"]._mail(p.email, self.subject.strip(), self._letter(p))]
        if not sent:
            raise UserError("No email went out. Check the address of %s." % ", ".join(partners.mapped("name") or ["the person"]))
        missed = [p.name for p in partners if p.name not in sent]
        return "Sent to %s%s" % (", ".join(sent), ". No email for %s" % ", ".join(missed) if missed else "")

    def _log(self, record, result):
        record.message_post(body=Markup("<b>%s</b><br/>%s<br/>%s") % (dict(AGENTS)[self.agent], result, self.subject or self.title), subtype_xmlid="mail.mt_note")

    def _do_send(self):
        result = self._mail(self.partner_id)
        self._log(self.purchase_id or self.job_id or self.sale_id, result)
        return result

    def _do_call_shop(self):
        return "Called"

    # ------------------------------------------------------------ reminders that may go out alone
    @api.model
    def _working_hour(self):
        now = pytz.utc.localize(fields.Datetime.now()).astimezone(pytz.timezone(self.env.company.partner_id.tz or "Asia/Kolkata"))
        return now.weekday() < 6 and 9 <= now.hour < 18

    @api.model
    def _send_alone(self):
        if not self._on("alone") or not self._working_hour():
            return
        for work in self.search([("state", "=", "waiting"), ("kind", "in", SELF_SEND)], order="id", limit=100):
            if not work._on(work.agent):
                continue
            try:
                with self.env.cr.savepoint():
                    work._approve("Sent by the agent")
            except UserError as exc:
                work.write({"state": "failed", "result": str(exc)[:200], "decided_on": fields.Datetime.now()})
            except Exception:
                _logger.exception("Agent work %s was not sent", work.id)
            if not modules.module.current_test:
                self.env.cr.commit()  # a mail that went out is remembered, whatever happens next


class WorkLine(models.Model):
    _name = "os.work.line"
    _description = "Line read from a request"
    _order = "id"

    work_id = fields.Many2one("os.work", required=True, ondelete="cascade", index=True)
    name = fields.Char("Part", required=True)
    part_number = fields.Char("Part no.")
    qty = fields.Float("Quantity", digits=(16, 3))
    unit = fields.Char(default="nos")
    kind = fields.Selection([("made", "Made to drawing"), ("bought", "Bought")], "How we get it", default="made", required=True)
    process_id = fields.Many2one("os.process", "Process")
    material = fields.Char()
    finish = fields.Char()
    file_id = fields.Many2one("ir.attachment", "Drawing", domain="[('id', 'in', parent_files)]")
    parent_files = fields.Many2many("ir.attachment", compute="_compute_parent_files")
    question = fields.Char("Missing")

    def _compute_parent_files(self):
        for line in self:
            line.parent_files = self.env["ir.attachment"].sudo().search([("res_model", "=", "sale.order"), ("res_id", "=", line.work_id.sale_id.id)]) if line.work_id.sale_id else False
