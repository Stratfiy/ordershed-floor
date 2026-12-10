# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class MrpWorkcenter(models.Model):
    _inherit = "mrp.workcenter"

    floor_operator_ids = fields.Many2many("hr.employee", "floor_workcenter_operator_rel", "workcenter_id", "employee_id", string="Operators",
                                          help="Who normally runs this machine. Used to warn when an operator is absent.")
