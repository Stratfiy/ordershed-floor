# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _init_odoobot(self):
        """No scripted chat tutorial for new users: it teaches the upstream
        product by name. Automatic messages still come from the "Floor" user."""
        self.ensure_one()
        self.sudo().odoobot_state = "disabled"
        return self.env["discuss.channel"]
