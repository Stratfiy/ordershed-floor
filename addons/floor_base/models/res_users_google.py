# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _auth_oauth_signin(self, provider, validation, params):
        """Let a person who already has a Floor login use "Sign in with Google".

        The first time, their Google account is tied to the Floor login whose
        login name is the same email address. Three conditions, all required:
        the provider is Google, Google says the email is verified, and exactly
        one Floor login has that email and is not tied to any account yet.
        A Google account with no matching Floor login goes down the normal
        sign-up path and gets a new portal login, with no back-office access.
        """
        google = self.env.ref("auth_oauth.provider_google", raise_if_not_found=False)
        email = (validation.get("email") or "").strip().lower()
        verified = validation.get("email_verified") in (True, "true", "True")
        if google and provider == google.id and email and verified:
            oauth_uid = validation["user_id"]
            already = self.search_count(
                [("oauth_uid", "=", oauth_uid), ("oauth_provider_id", "=", provider)]
            )
            if not already:
                users = self.search([("login", "=ilike", email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"))])
                users = users.filtered(lambda u: u.login.strip().lower() == email)
                if len(users) == 1 and not users.oauth_uid:
                    users.write({"oauth_provider_id": provider, "oauth_uid": oauth_uid})
        return super()._auth_oauth_signin(provider, validation, params)
