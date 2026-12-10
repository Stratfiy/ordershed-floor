# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import UserError

P = "floor_social.linkedin_"


class FloorSocialLinkedinSetup(models.TransientModel):
    _name = "floor.social.linkedin.setup"
    _description = "Connect LinkedIn"

    client_id = fields.Char(string="Client ID")
    client_secret = fields.Char(string="Client secret", help="Leave empty to keep the one already saved.")
    secret_saved = fields.Boolean(readonly=True)
    include_pages = fields.Boolean(
        string="Also connect company pages",
        help="Needs LinkedIn's Community Management API on your LinkedIn app, which LinkedIn approves by request.",
    )
    redirect_url = fields.Char(string="Redirect URL to enter in LinkedIn", readonly=True)

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        icp = self.env["ir.config_parameter"].sudo()
        values.update(
            client_id=icp.get_str(P + "client_id") or False,
            secret_saved=bool(icp.get_str(P + "client_secret")),
            include_pages=icp.get_str(P + "pages") == "1",
            redirect_url=self.get_base_url() + "/floor_social/linkedin/callback",
        )
        return values

    def action_connect(self):
        self.ensure_one()
        if not self.env.user.has_group("floor_social.group_manager"):
            raise UserError("Only a publisher can connect accounts.")
        icp = self.env["ir.config_parameter"].sudo()
        if not (self.client_id or "").strip():
            raise UserError("Enter the Client ID from your LinkedIn app.")
        if not (self.client_secret or "").strip() and not icp.get_str(P + "client_secret"):
            raise UserError("Enter the Client secret from your LinkedIn app.")
        icp.set_str(P + "client_id", self.client_id.strip())
        if (self.client_secret or "").strip():
            icp.set_str(P + "client_secret", self.client_secret.strip())
        icp.set_str(P + "pages", "1" if self.include_pages else "0")
        return {"type": "ir.actions.act_url", "url": "/floor_social/linkedin/connect", "target": "self"}
