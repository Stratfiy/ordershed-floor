# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import hashlib
import time

from odoo import models
from odoo.exceptions import AccessDenied

PREFIX = "floor_signin.token."
LIFETIME = 60  # seconds between the password check and arriving in the company's Floor


def _key(token):
    return PREFIX + hashlib.sha256(token.encode()).hexdigest()


class ResUsers(models.Model):
    _inherit = "res.users"

    def _floor_signin_mint(self, token):
        """Remember a one-time token for this user. Called after the password was checked."""
        self.ensure_one()
        icp = self.env["ir.config_parameter"].sudo()
        now = int(time.time())
        for old in icp.search([("key", "=like", PREFIX + "%")]):
            if int((old.value or "0|0").split("|")[-1] or 0) < now:
                old.unlink()
        icp.set_str(_key(token), "%d|%d" % (self.id, now + LIFETIME))

    def _check_credentials(self, credential, env):
        try:
            return super()._check_credentials(credential, env)
        except AccessDenied:
            token = credential.get("token")
            if not (credential.get("type") == "floor_token" and token and self.env.user.active):
                raise
            icp = self.env["ir.config_parameter"].sudo()
            row = icp.search([("key", "=", _key(token))], limit=1)
            if not row:
                raise
            uid, expires = (row.value or "0|0").split("|")
            row.unlink()  # one use only, right or wrong
            if int(uid) != self.env.uid or int(expires) < time.time():
                raise
            # mfa default: a user with two-factor turned on is still asked for the code
            return {"uid": self.env.uid, "auth_method": "floor_signin", "mfa": "default"}
