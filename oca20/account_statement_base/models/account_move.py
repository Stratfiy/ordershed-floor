# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
# Odoo 20 port: the boolean `checked` on account.move was replaced by the
# `review_state` selection. Keep `checked` as a compatibility field so the
# OCA statement/reconcile modules keep working unchanged.

from odoo import api, fields, models

# "no_review" (the default) matches the Odoo 19 default checked=True
NOT_CHECKED = ("todo", "anomaly")


class AccountMove(models.Model):
    _inherit = "account.move"

    checked = fields.Boolean(
        compute="_compute_checked",
        inverse="_inverse_checked",
        store=True,
        copy=False,
        help="Compatibility with Odoo 19: False when the entry is to review.",
    )

    @api.depends("review_state")
    def _compute_checked(self):
        for move in self:
            move.checked = move.review_state not in NOT_CHECKED

    def _inverse_checked(self):
        for move in self:
            if move.checked and move.review_state in NOT_CHECKED:
                move.review_state = "reviewed"
            elif not move.checked and move.review_state not in NOT_CHECKED:
                move.review_state = "todo"
