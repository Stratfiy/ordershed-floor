# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class FloorSocialAccount(models.Model):
    _name = "floor.social.account"
    _description = "Social account"
    _order = "platform, kind, name"

    name = fields.Char(required=True)
    platform = fields.Selection([("linkedin", "LinkedIn")], required=True, default="linkedin")
    kind = fields.Selection([("profile", "Personal profile"), ("page", "Company page")], required=True, default="profile")
    urn = fields.Char(string="LinkedIn identifier", required=True, readonly=True)
    # the token is a password for the account: never shown, never sent to the browser
    access_token = fields.Char(groups="base.group_system", copy=False)
    token_expires = fields.Datetime(string="Connected until", readonly=True, copy=False)
    connected_by = fields.Many2one("res.users", readonly=True, copy=False)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)
    active = fields.Boolean(default=True)
    status = fields.Selection(
        [("connected", "Connected"), ("expired", "Reconnect needed")], compute="_compute_status"
    )

    _urn_unique = models.Constraint("unique(urn, company_id)", "This account is already connected.")

    @api.depends("token_expires")
    def _compute_status(self):
        now = fields.Datetime.now()
        for account in self:
            live = account.token_expires and account.token_expires > now
            account.status = "connected" if live else "expired"

    @api.depends("name", "kind")
    def _compute_display_name(self):
        labels = dict(self._fields["kind"].selection)
        for account in self:
            account.display_name = f"{account.name} ({labels.get(account.kind, '')})"
