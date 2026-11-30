# Copyright 2017 Camptocamp SA
# Copyright 2019 ForgeFlow S.L. (https://www.forgeflow.com)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class MaintenanceRequest(models.Model):
    _inherit = "maintenance.request"

    maintenance_kind_id = fields.Many2one(
        comodel_name="maintenance.kind",
        ondelete="restrict",
    )
    maintenance_plan_id = fields.Many2one(
        comodel_name="maintenance.plan",
        ondelete="restrict",
    )

    # Odoo 20 port: maintenance.request lost its `request_date` field (only
    # schedule_date remains). This module plans by request date, so keep it.
    request_date = fields.Date(
        "Request Date",
        default=fields.Date.context_today,
        tracking=True,
        help="Date requested for the maintenance to happen",
    )
    # Odoo 20 port: maintenance.request kept only instruction_text. Plans can
    # carry PDF or Google Slide instructions, so keep those fields here.
    instruction_type = fields.Selection(
        [("pdf", "PDF"), ("google_slide", "Google Slide"), ("text", "Text")],
        string="Instruction",
        default="text",
    )
    instruction_pdf = fields.Binary("PDF")
    instruction_google_slide = fields.Char(
        "Google Slide",
        help="Paste the url of your Google Slide. "
        "Make sure the access to the document is public.",
    )
