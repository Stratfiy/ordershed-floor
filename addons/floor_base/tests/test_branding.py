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


@tagged("post_install", "-at_install")
class TestToday(TransactionCase):
    def test_overview(self):
        """The Today screen loads for an ordinary user and only lists areas they can read."""
        user = self.env["res.users"].create(
            {
                "name": "Supervisor",
                "login": "floor_supervisor",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        data = self.env["floor.today"].with_user(user).get_overview()
        self.assertIn(self.env.company.name, data["greeting"])
        self.assertLessEqual(len(data["tiles"]), 4)
        for area in data["areas"]:
            for line in area["lines"]:
                self.assertTrue(self.env[line["model"]].with_user(user).has_access("read"))

    def test_rupee_grouping(self):
        self.env.company.currency_id = self.env.ref("base.INR")
        money = self.env["floor.today"]._money
        self.assertEqual(money(76700), "₹76,700")
        self.assertEqual(money(162368), "₹1,62,368")
        self.assertEqual(money(12345678), "₹1,23,45,678")

    def test_app_names(self):
        menus = self.env["ir.ui.menu"].load_menus(False)
        names = [menus[m]["name"] for m in menus["root"]["children"]]
        self.assertEqual(names[0], "Today")
        self.assertNotIn("Tests", names)
