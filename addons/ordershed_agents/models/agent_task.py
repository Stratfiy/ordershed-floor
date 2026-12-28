# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What an agent wants to do for a buyer, and the person's answer.

An agent only ever drafts. Approving a draft asks OrderShed for a price: it does not buy, and no money moves.
The quote that follows still has to be accepted on the portal. Every draft and answer stays here as the record.
"""
import logging
import secrets
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
DAYS_OPEN = 14


def show(qty):
    return ("%.3f" % (qty or 0)).rstrip("0").rstrip(".")


class AgentTask(models.Model):
    _name = "os.agent.task"
    _description = "Agent work"
    _order = "id desc"
    _rec_name = "title"

    company_id = fields.Many2one("res.partner", "Buyer", required=True, index=True, ondelete="cascade")
    user_id = fields.Many2one("res.users", "Asked", required=True, ondelete="cascade")
    agent = fields.Selection([("stock", "Stock agent"), ("mail", "Email agent")], required=True)
    title = fields.Char(required=True)
    detail = fields.Text("Why")
    state = fields.Selection([("waiting", "Waiting for approval"), ("done", "Approved"), ("rejected", "Rejected"),
                              ("expired", "Not answered")], default="waiting", required=True, index=True)
    line_ids = fields.One2many("os.agent.line", "task_id", "Items")
    needed_by = fields.Date()
    order_id = fields.Many2one("sale.order", "Request", readonly=True, ondelete="set null")
    source_key = fields.Char(index=True, help="The email it came from, so one email is never used twice.")
    token = fields.Char(default=lambda s: secrets.token_urlsafe(32), groups="base.group_system", copy=False)
    asked_on = fields.Datetime(readonly=True)
    decided_on = fields.Datetime(readonly=True)
    decided_by = fields.Char(readonly=True)

    _token_unique = models.Constraint("UNIQUE(token)", "Each approval link is used once.")
    _source_unique = models.Constraint("UNIQUE(user_id, source_key)", "This email was already read.")

    def _url(self):
        return "%s/a/%s" % (self.get_base_url(), self.sudo().token)

    def _files(self):
        return self.env["ir.attachment"].sudo().search([("res_model", "=", self._name), ("res_id", "in", self.ids)], order="id")

    def _is_open(self):
        self.ensure_one()
        return self.state == "waiting" and self.create_date > fields.Datetime.now() - timedelta(days=DAYS_OPEN)

    # ------------------------------------------------------------ the person's answer
    def _decide(self, yes, who, quantities=None):
        """Approve or reject, once. `quantities` maps line ids to the numbers the person typed."""
        self.ensure_one()
        task = self.sudo()
        self.env.cr.execute("SELECT state FROM os_agent_task WHERE id = %s FOR UPDATE", [task.id])
        task.invalidate_recordset(["state"])
        if not task._is_open():
            raise UserError("This was already answered, or it is too old.")
        answer = {"decided_on": fields.Datetime.now(), "decided_by": (who or "")[:120]}
        if not yes:
            task.write(dict(answer, state="rejected"))
            task._files().unlink()
            return task.order_id
        for line in task.line_ids:
            qty = (quantities or {}).get(line.id, line.qty)
            if not 0 <= qty < 1e8:
                raise UserError("Please check the quantity of %s." % line.name)
            line.qty = qty
        task.line_ids.filtered(lambda l: not l.qty).unlink()
        if not task.line_ids and not task._files():
            raise UserError("Nothing is left to order. Choose Reject instead.")
        order = task._request()
        task.write(dict(answer, state="done", order_id=order.id))
        return order

    def _request(self):
        """The buyer's requirement in Floor, the same as one sent on the portal."""
        text = "\n".join(l._text() for l in self.line_ids) or "(see attached files)"
        SO = self.env["sale.order"].sudo()
        order = SO.create({"partner_id": self.user_id.partner_id.id, "os_from_portal": True, "commitment_date": self.needed_by or False,
                           "os_requirement": "%s\n\n%s" % (text, self.detail or "")})
        files = self._files()
        files.write({"res_model": "sale.order", "res_id": order.id})
        order.message_post(body="Drafted by the %s, approved by the buyer." % dict(self._fields["agent"].selection)[self.agent].lower(),
                           attachment_ids=files.ids, subtype_xmlid="mail.mt_note")
        order.activity_schedule("mail.mail_activity_data_todo", user_id=(order.user_id or self.env.ref("base.user_admin")).id,
                                summary="Quote this requirement", note="Read it (AI can help), price it, send the quote.")
        return order

    # ------------------------------------------------------------ asking, where the person works
    def _soon(self):
        """Ask in a moment, outside the page the person is waiting for."""
        cron = self.env.ref("ordershed_agents.cron_ask", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    @api.model
    def _ask_waiting(self):
        old = fields.Datetime.now() - timedelta(days=DAYS_OPEN)
        gone = self.sudo().search([("state", "=", "waiting"), ("create_date", "<=", old)])
        gone._files().unlink()
        gone.write({"state": "expired"})
        for task in self.sudo().search([("state", "=", "waiting"), ("asked_on", "=", False)], order="id", limit=200):
            task.asked_on = fields.Datetime.now()  # first, so a mail problem can never send it twice
            task._ask()

    def _ask(self):
        rows = Markup("").join(Markup("<tr><td style='padding:4px 16px 4px 0'>%s</td><td>%s %s</td></tr>") % (
            l.name, show(l.qty), l.unit or "") for l in self.line_ids)
        files = self._files().mapped("name")
        self.env["akbar.brain"]._mail(self.user_id.email or self.user_id.login, "Approve? %s" % self.title, Markup(
            "<p>Hello %s,</p><p>%s</p><table>%s</table>%s"
            "<p><a href='%s' style='background:#2F6FB0;color:#fff;padding:10px 18px;border-radius:6px;text-decoration:none'>Check and approve</a></p>"
            "<p>Approving asks OrderShed for a price. It does not place an order.</p>") % (
                self.user_id.name, self.detail or self.title, rows,
                Markup("<p>Files: %s</p>") % ", ".join(files) if files else "", self._url()))
        text = "%s\n%s" % (self.title, "\n".join("- %s: %s %s" % (l.name, show(l.qty), l.unit or "") for l in self.line_ids[:10]))
        self.env["os.chat.hook"].sudo().search([("company_id", "=", self.company_id.id)])._say(text, self._my_url())

    def _my_url(self):
        """For a shared chat channel: a page that needs a login, never the personal approval link."""
        return "%s/my/agents" % self.get_base_url()


class AgentLine(models.Model):
    _name = "os.agent.line"
    _description = "Item in agent work"

    task_id = fields.Many2one("os.agent.task", required=True, index=True, ondelete="cascade")
    item_id = fields.Many2one("os.buyer.item", "Stock item", index=True, ondelete="set null")
    name = fields.Char(required=True)
    code = fields.Char()
    unit = fields.Char()
    qty = fields.Float(digits=(16, 3))
    received = fields.Boolean()

    def _text(self):
        return "%s %s x %s%s" % (show(self.qty), self.unit or "nos", self.name, " (your code %s)" % self.code if self.code else "")

    def _arrived(self, who):
        """Put what arrived into the buyer's stock, once."""
        for line in self.sudo().filtered(lambda l: l.item_id and not l.received and l.task_id.state == "done"):
            line.received = True
            line.item_id._change("received", line.qty, who, line.task_id.order_id.name)


class OrderUpdate(models.Model):
    _inherit = "os.order.update"

    @api.model_create_multi
    def create(self, vals_list):
        updates = super().create(vals_list)
        for update in updates.filtered(lambda u: u.step == "delivered" and u.sale_id):
            self.env["os.agent.line"].sudo().search([("task_id.order_id", "=", update.sale_id.id)])._arrived("Order %s arrived" % update.sale_id.name)
        return updates


class AgentUse(models.Model):
    _name = "os.agent.use"
    _description = "AI use by agents"

    tokens = fields.Integer()
