# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What Decibyl is allowed to say about the company. People write these; the AI only finds and rewords them."""
import re

from odoo import api, fields, models

AUDIENCE = [("all", "Everyone"), ("buyer", "Buyers and visitors"), ("supplier", "Suppliers"), ("staff", "Our team only")]
SKIP = set("a an and are as at be by can do does for from get have how i if in is it me my of on or our please the "
           "their them there they this to us we what when where which who will with would you your".split())


def words(text):
    """Lower-case words worth matching, with a plain plural s taken off."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if w not in SKIP:
            out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


class AkbarAnswer(models.Model):
    _name = "akbar.answer"
    _description = "Decibyl answer"
    _order = "sequence, id"

    name = fields.Char("Question", required=True)
    answer = fields.Text(required=True)
    keywords = fields.Char(help="Other words people use for this, separated by spaces.")
    audience = fields.Selection(AUDIENCE, default="all", required=True, string="Who may see it")
    link = fields.Char(help="A page with more, e.g. https://www.ordershed.com/faq/")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    @api.model
    def _find(self, text, audiences, limit=3):
        """The best matching answers this person may see. Plain word matching, so the same question
        always finds the same answer."""
        asked = words(text)
        if not asked:
            return self.browse()
        scored = []
        for item in self.sudo().search([("audience", "in", list(audiences))]):
            hit = 3 * len(asked & words(item.keywords)) + 2 * len(asked & words(item.name)) + len(asked & words(item.answer))
            if hit >= 2:
                scored.append((-hit, item.sequence, item.id))
        return self.browse([i for _h, _s, i in sorted(scored)[:limit]])
