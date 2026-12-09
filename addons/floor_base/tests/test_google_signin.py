# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json

from odoo.exceptions import AccessDenied
from odoo.tests import TransactionCase, tagged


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
        return self.env["res.users"]._auth_oauth_signin(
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
