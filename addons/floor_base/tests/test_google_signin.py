# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
from unittest.mock import patch
from urllib.parse import urlencode

from odoo.exceptions import AccessDenied
from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestGoogleSignin(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.google = cls.env.ref("auth_oauth.provider_google")
        cls.user = cls.env["res.users"].create(
            {"name": "Shop Owner", "login": "Owner@Example-Shop.in", "email": "owner@example-shop.in"}
        )
        cls.params = {"access_token": "tok", "state": json.dumps({})}

    def _signin(self, provider=None, **validation):
        users = self.env["res.users"]
        if "website" in self.env:  # a web request always carries its website; a direct call has to say it
            users = users.with_context(host_id=self.env["website"].search([], limit=1).id)
        return users._auth_oauth_signin(
            provider or self.google.id, validation, self.params
        )

    def test_sign_up_is_open(self):
        scope = self.env["ir.config_parameter"].sudo().get_str("auth_signup.invitation_scope")
        self.assertEqual(scope, "b2c")

    def test_vendor_signin_is_switched_off(self):
        self.assertFalse(self.env.ref("auth_oauth.provider_openerp").enabled)

    def test_existing_login_is_tied_on_first_google_signin(self):
        login = self._signin(user_id="g-1", email="owner@example-shop.in", email_verified=True)
        self.assertEqual(login, self.user.login)
        self.assertEqual(self.user.oauth_uid, "g-1")
        self.assertEqual(self.user.oauth_provider_id, self.google)
        # second time goes through the normal path
        self.assertEqual(self._signin(user_id="g-1", email="owner@example-shop.in", email_verified="true"), self.user.login)

    def test_unverified_email_is_refused(self):
        with self.assertRaises(AccessDenied):
            self._signin(user_id="g-2", email="owner@example-shop.in", email_verified=False)
        self.assertFalse(self.user.oauth_uid)

    def test_stranger_gets_a_portal_login_only(self):
        login = self._signin(user_id="g-3", email="stranger@elsewhere.com", email_verified=True, name="A Stranger")
        new = self.env["res.users"].search([("login", "=", login)])
        self.assertEqual(len(new), 1)
        self.assertTrue(new.share, "a self-registered person must not get back-office access")
        self.assertFalse(new.has_group("base.group_user"))
        self.assertFalse(self.user.oauth_uid)

    def test_login_already_tied_is_not_taken_over(self):
        self._signin(user_id="g-1", email="owner@example-shop.in", email_verified=True)
        with self.assertRaises(AccessDenied):
            self._signin(user_id="g-other", email="owner@example-shop.in", email_verified=True)
        self.assertEqual(self.user.oauth_uid, "g-1")

    def test_other_providers_never_tie_by_email(self):
        other = self.google.copy({"name": "Other provider", "enabled": True})
        with self.assertRaises(AccessDenied):
            self._signin(provider=other.id, user_id="x-1", email="owner@example-shop.in", email_verified=True)
        self.assertFalse(self.user.oauth_uid)

    def test_wildcards_in_email_do_not_match_other_logins(self):
        self._signin(user_id="g-4", email="%@example-shop.in", email_verified=True)
        self.assertFalse(self.user.oauth_uid)


@tagged("post_install", "-at_install")
class TestGoogleSigninOnTheWeb(HttpCase):
    def test_stranger_signs_up_from_the_browser(self):
        """The whole way in: Google sends the person back to Floor and a portal login is made."""
        google = self.env.ref("auth_oauth.provider_google")
        google.enabled = True
        said = {"user_id": "g-web-1", "email": "web@elsewhere.com", "email_verified": True, "name": "Web Stranger"}
        state = json.dumps({"d": self.env.cr.dbname, "p": google.id, "r": "/my"})
        with patch.object(type(self.env["res.users"]), "_auth_oauth_validate", lambda *a: dict(said)):
            res = self.url_open("/auth_oauth/signin?" + urlencode({"state": state, "access_token": "tok"}), allow_redirects=False)
        new = self.env["res.users"].search([("login", "=", "web@elsewhere.com")])
        self.assertEqual(len(new), 1, res.headers.get("Location"))
        self.assertTrue(new.share and new.company_id)
