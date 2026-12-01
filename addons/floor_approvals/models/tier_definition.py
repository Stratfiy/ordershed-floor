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
    floor_partner_ids = fields.Many2many(
        "res.partner",
        "tier_definition_floor_partner_rel",
        "definition_id",
        "partner_id",
        string="Only these vendors or customers",
        help="Empty = every vendor or customer.",
    )
    floor_product_categ_ids = fields.Many2many(
        "product.category",
        "tier_definition_floor_categ_rel",
        "definition_id",
        "categ_id",
        string="Only these item categories",
        help="The rule applies when at least one line is in one of these categories "
        "(or a category under them). Empty = every item.",
    )
    floor_department_ids = fields.Many2many(
        "hr.department",
        "tier_definition_floor_department_rel",
        "definition_id",
        "department_id",
        string="Only these departments",
        help="Department of the person who made the document. Empty = everybody.",
    )
    review_type = fields.Selection(
        selection_add=[("floor_manager", "The manager of the person who made it")],
        ondelete={"floor_manager": "set default"},
    )
    floor_min_approvals = fields.Integer(
        string="Approvals needed",
        default=1,
        help="With a group as approver: how many different people must approve.",
    )
    floor_order = fields.Integer(
        string="Order",
        default=10,
        help="Drag the rules in the list. When several apply to one document, the one on top is asked first.",
    )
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

    # The engine asks the highest `sequence` first. People think top-down, so the list is
    # dragged on `floor_order` (top = first) and `sequence` is kept as its mirror image.
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "floor_order" in vals:
                vals["sequence"] = 10000 - vals["floor_order"]
            elif "sequence" in vals:
                vals["floor_order"] = 10000 - vals["sequence"]
            else:
                vals["sequence"] = 10000 - 10
        return super().create(vals_list)

    def write(self, vals):
        if "floor_order" in vals:
            vals = dict(vals, sequence=10000 - vals["floor_order"])
        elif "sequence" in vals:
            vals = dict(vals, floor_order=10000 - vals["sequence"])
        return super().write(vals)

    @api.constrains("floor_min_approvals", "review_type")
    def _check_floor_min_approvals(self):
        for definition in self:
            if definition.floor_min_approvals < 1:
                raise ValidationError(self.env._("At least one approval is needed."))
            if definition.floor_min_approvals > 1 and definition.review_type != "group":
                raise ValidationError(
                    self.env._("More than one approval is only possible when a group approves.")
                )

    @api.constrains("floor_min_amount", "floor_remind_after_hours", "floor_escalate_after_hours")
    def _check_floor_numbers(self):
        for definition in self:
            if (
                definition.floor_min_amount < 0
                or definition.floor_remind_after_hours < 0
                or definition.floor_escalate_after_hours < 0
            ):
                raise ValidationError(self.env._("Amounts and hours cannot be negative."))
