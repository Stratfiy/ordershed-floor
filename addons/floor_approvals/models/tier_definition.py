# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class TierDefinition(models.Model):
    _inherit = "tier.definition"

    floor_min_amount = fields.Monetary(
        string="Only from amount",
        currency_field="floor_currency_id",
        help="The rule applies when the document total is this much or more "
        "(in the company currency). Leave at 0 to apply it to every document.",
    )
    floor_currency_id = fields.Many2one("res.currency", compute="_compute_floor_currency_id")
    floor_remind_after_hours = fields.Float(
        string="Remind after (hours)",
        default=24.0,
        help="0 = no reminder.",
    )
    floor_escalate_after_hours = fields.Float(
        string="Escalate after (hours)",
        default=48.0,
        help="With no answer after this long, the approval also goes to the next person up. "
        "0 = never escalate.",
    )
    floor_working_hours_only = fields.Boolean(
        string="Count working hours only",
        default=True,
        help="Nights, weekly offs and company holidays do not count.",
    )
    floor_escalation_user_id = fields.Many2one(
        "res.users",
        string="Escalate to",
        help="Empty = the company's final approver.",
    )

    @api.depends("company_id")
    def _compute_floor_currency_id(self):
        for definition in self:
            definition.floor_currency_id = (definition.company_id or self.env.company).currency_id

    @api.constrains("floor_min_amount", "floor_remind_after_hours", "floor_escalate_after_hours")
    def _check_floor_numbers(self):
        for definition in self:
            if (
                definition.floor_min_amount < 0
                or definition.floor_remind_after_hours < 0
                or definition.floor_escalate_after_hours < 0
            ):
                raise ValidationError(self.env._("Amounts and hours cannot be negative."))
