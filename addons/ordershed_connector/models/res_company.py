# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    ordershed_mode = fields.Selection(
        [("supply", "Supply"), ("sourcing", "Sourcing"), ("both", "Both")],
        default="supply",
        string="OrderShed mode",
    )
    ordershed_final_test_id = fields.Many2one(
        "qc.test", string="Final inspection for OrderShed jobs"
    )
