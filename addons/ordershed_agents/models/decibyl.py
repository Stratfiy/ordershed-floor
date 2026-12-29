# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Decibyl can show a signed-in buyer their own stock and what waits for them."""
from odoo import api, models

from .agent_task import show


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    def _used(self, day, month):
        calls, tokens = super()._used(day, month)
        Use = self.env["os.agent.use"].sudo()
        return calls + Use.search_count([("create_date", ">", day)]), tokens + sum(Use.search([("create_date", ">=", month)]).mapped("tokens"))

    @api.model
    def _stock_of(self, chat):
        """A login is needed: an emailed code alone does not open a company's stock."""
        Item = self.env["os.buyer.item"].sudo()
        if not chat.user_id or chat._is_staff() or not self._is_buyer(chat):
            return Item
        return Item.search([("company_id", "=", self._company_of(chat).id)])

    @api.model
    def _tools(self, chat):
        tools = super()._tools(chat)
        if self._stock_of(chat):
            tools["my_stock"] = ("This buyer's own stock list: what is in stock, the minimum, what is low, and reorders waiting for approval.",
                                 {"text": {"type": "string", "description": "Part of an item's name or code. Leave out for the low items."}}, [])
        return tools

    def _look_my_stock(self, turn, text=""):
        items = self._stock_of(turn.chat)
        text = str(text or "").strip().lower()
        items = items.filtered(lambda i: text in ("%s %s" % (i.code or "", i.name)).lower()) if text else items.filtered("low")
        waiting = self.env["os.agent.task"].sudo().search([("company_id", "=", self._company_of(turn.chat).id), ("state", "=", "waiting")])
        return {"items": [{"item": i.name, "code": i.code or None, "in_stock": "%s %s" % (show(i.qty), i.unit or ""), "minimum": show(i.min_qty),
                           "low": i.low, "where": i.place or None} for i in items[:20]],
                "waiting_for_approval": waiting.mapped("title"), "approve_here": "%s/my/agents" % turn.chat.get_base_url()}

    @api.model
    def _menu(self, chat):
        items = super()._menu(chat)
        return items[:-1] + [{"label": "Low stock", "do": "low_stock"}] + items[-1:] if self._stock_of(chat) else items

    def _do_low_stock(self, chat):
        low = self._stock_of(chat).filtered("low")
        if not low:
            return "Nothing is at or below its minimum.", []
        return "These are at or below their minimum. Reorders wait for you on your approvals page.", [
            {"type": "list", "rows": [[i.name, "%s %s left, minimum %s" % (show(i.qty), i.unit or "", show(i.min_qty))] for i in low[:15]]},
            {"type": "links", "items": [{"label": "Open approvals", "url": "%s/my/agents" % chat.get_base_url()}]}]
