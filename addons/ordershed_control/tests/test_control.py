# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestControl(TransactionCase):

    def test_counts_open_the_same_list(self):
        page = self.env["os.control"].create({})
        before = page.to_price
        self.env["sale.order"].create({"partner_id": self.env["res.partner"].create({"name": "Buyer"}).id, "os_from_portal": True})
        page.invalidate_recordset()
        self.assertEqual(page.to_price, before + 1)
        for key in ("to_price", "quoted", "running", "buyer_problem", "new_shops", "jobs_open", "shop_quotes", "questions", "shop_problem", "unanswered", "certificates", "on_the_way", "payouts", "agent_work",
                    "enquiries", "approvals", "chats", "late_todos"):
            if page[key] < 0:
                self.assertEqual(key, "approvals")  # the only list whose app is optional
                continue
            action = page.with_context(what=key).open_list()
            self.assertEqual(self.env[action["res_model"]].search_count(action["domain"]), page[key], key)

    def test_switches(self):
        get = self.env["ir.config_parameter"].get_str
        page = self.env["os.control"].create({"buyer_app": False, "pilots": "Asha@Vega.test, ", "bot_team": True, "bot_public": True, "prepaid": True})
        page.save_switches()
        self.assertEqual([get(k) for k in ("ordershed_app.on", "ordershed_app.pilots", "floor_akbar.public")], ["0", "asha@vega.test", "1"])
        again = self.env["os.control"].create({})
        self.assertTrue(again.bot_public and again.prepaid and again.bot_team and not again.buyer_app)
        self.assertTrue(self.env.company.os_prepaid)

    def test_sales_person_sees_but_cannot_switch(self):
        user = new_test_user(self.env, "sam@ordershed.test", groups="sales_team.group_sale_salesman")
        page = self.env["os.control"].with_user(user).create({"bot_public": True})
        self.assertGreaterEqual(page.to_price, 0)
        self.assertFalse(page.is_admin)
        with self.assertRaises(AccessError):
            page.save_switches()
