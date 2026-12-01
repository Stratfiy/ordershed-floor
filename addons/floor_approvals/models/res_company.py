# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    floor_approval_owner_id = fields.Many2one(
        "res.users",
        string="Final approver",
        help="The person approvals end with: the owner or managing director. Approvals "
        "that nobody answers are escalated here. This person may approve their own documents.",
    )
    floor_block_self_approval = fields.Boolean(
        string="Nobody approves their own document",
        default=True,
        help="The person who made a document cannot approve it. The final approver is the exception.",
    )
    floor_reject_reason_required = fields.Boolean(
        string="A rejection needs a reason",
        default=True,
    )
    floor_approval_tolerance = fields.Float(
        string="Allowed increase after approval (%)",
        default=10.0,
        help="A confirmed order may grow by this much over the approved amount. "
        "Above it, the change is refused and the order has to be approved again.",
    )
