# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class QcInspection(models.Model):
    _inherit = "qc.inspection"

    ordershed_job_id = fields.Many2one("ordershed.job.offer", index=True, copy=False)

    @api.model
    def object_selection_values(self):
        result = super().object_selection_values()
        result.append(("mrp.production", "Manufacturing Order"))
        return result
