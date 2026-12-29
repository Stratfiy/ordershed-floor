# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Staff can ask Decibyl what is waiting for them. Approving happens on the list in Floor, where the whole message can be read."""
from odoo import api, models


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    def _crew_waiting(self, chat):
        Work = self.env["os.work"]
        return Work.search([("state", "=", "waiting")], limit=50) if chat._is_staff() and Work.has_access("write") else Work

    @api.model
    def _tools(self, chat):
        tools = super()._tools(chat)
        if chat._is_staff() and self.env["os.work"].has_access("write"):
            tools["agent_work"] = ("Work the agents prepared that waits for our team's approval: price requests, reminders to shops, follow-ups to buyers.", {}, [])
        return tools

    def _look_agent_work(self, turn):
        work = self._crew_waiting(turn.chat)
        return {"waiting": [{"task": dict(w._fields["kind"].selection)[w.kind], "about": w.title, "why": w.why, "urgent": w.urgent} for w in work[:15]], "count": len(work),
                "approve_here": "%s/odoo/action-ordershed_crew.action_work" % turn.chat.get_base_url()}

    @api.model
    def _menu(self, chat):
        items = super()._menu(chat)
        return items[:-1] + [{"label": "Work to approve", "do": "agent_work"}] + items[-1:] if self._crew_waiting(chat) else items

    def _do_agent_work(self, chat):
        work = self._crew_waiting(chat)
        if not work:
            return "Nothing waits for you.", []
        return "%d thing%s wait%s for your yes." % (len(work), "" if len(work) == 1 else "s", "s" if len(work) == 1 else ""), [
            {"type": "list", "rows": [[w.title, dict(w._fields["kind"].selection)[w.kind]] for w in work[:12]]},
            {"type": "links", "items": [{"label": "Open the list", "url": "%s/odoo/action-ordershed_crew.action_work" % chat.get_base_url()}]}]
