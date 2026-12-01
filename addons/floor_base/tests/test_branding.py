# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import TransactionCase, tagged

from ..models.ir_http import rebrand


@tagged("post_install", "-at_install")
class TestBranding(TransactionCase):
    def test_rebrand(self):
        self.assertEqual(rebrand("Odoo Server Error"), "Floor Server Error")
        self.assertEqual(rebrand("OdooBot has a request"), "Floor has a request")
        # technical strings are left alone
        self.assertEqual(rebrand("/odoo/action-12"), "/odoo/action-12")
        self.assertEqual(rebrand("https://www.odoo.com"), "https://www.odoo.com")

    def test_web_client_terms(self):
        per_module, _lang = self.env["ir.http"]._get_translations_for_webclient(
            ["web", "mail"], "en_US"
        )
        terms = {m["id"]: m["string"] for m in per_module["web"]["messages"]}
        self.assertEqual(terms["Odoo Server Error"], "Floor Server Error")
        for data in per_module.values():
            for message in data["messages"]:
                self.assertNotRegex(message["string"], r"\bOdoo(Bot)?\b")

    def test_no_tutorial_chat(self):
        user = self.env["res.users"].create(
            {"name": "New operator", "login": "new_operator_floor"}
        )
        user._init_odoobot()
        self.assertEqual(user.odoobot_state, "disabled")
