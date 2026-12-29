# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestApp(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.vega = cls.env["res.partner"].create({"name": "Vega Drones", "is_company": True, "customer_rank": 1})
        cls.asha = new_test_user(cls.env, "asha@vega.test", groups="base.group_portal", password="portal-pass-1", name="Asha Rao")
        cls.asha.partner_id.parent_id = cls.vega
        cls.env["ir.config_parameter"].set_str("ordershed_app.on", "1")

    def test_off_until_switched_on(self):
        param = self.env["ir.config_parameter"].set_str
        param("ordershed_app.on", "0")
        order = self.env["sale.order"].create({"partner_id": self.asha.partner_id.id, "client_order_ref": "RFQ-1"})
        order.action_quotation_sent()
        self.authenticate("asha@vega.test", "portal-pass-1")
        for url in ("/my", "/my/requests", order.get_portal_url()):
            page = self.url_open(url)
            self.assertEqual(page.status_code, 200, url)
            self.assertNotIn('id="osa"', page.text, url)
            self.assertNotIn('class="osa-track"', page.text, url)
        page = self.url_open("/my/requests").text  # the plain page sends without any script
        self.assertIn('action="/my/requests/send"', page)
        self.assertNotIn("<dialog", page)
        param("ordershed_app.pilots", "x@y.test, Asha@Vega.test")
        self.assertIn('id="osa"', self.url_open("/my").text)
        self.assertIn("<dialog", self.url_open("/my/requests").text)

    def test_every_page_has_the_menu(self):
        order = self.env["sale.order"].create({"partner_id": self.asha.partner_id.id, "os_from_portal": True, "os_requirement": "x", "client_order_ref": "RFQ-9"})
        self.authenticate("asha@vega.test", "portal-pass-1")
        for url in ("/my", "/my/requests", "/my/offers", "/my/agents", "/my/apps", "/my/stock", "/my/stock/labels", "/my/invoices", "/my/account", order.get_portal_url()):
            res = self.url_open(url)
            self.assertEqual(res.status_code, 200, url)
            self.assertIn('id="osa"', res.text, url)
        self.assertIn("RFQ-9", self.url_open("/my").text)
        self.assertIn(order.name, self.url_open("/my/requests?find=rfq-9").text)
        self.assertNotIn(order.name, self.url_open("/my/requests?find=zzz").text)

    def test_home_shows_what_waits(self):
        item = self.env["os.buyer.item"].create({"company_id": self.vega.id, "user_id": self.asha.id, "name": "M8 bolt", "qty": 5, "min_qty": 4})
        item._change("used", 2, "x")
        order = self.env["sale.order"].create({"partner_id": self.asha.partner_id.id, "client_order_ref": "PO-5", "order_line": [
            (0, 0, {"product_id": self.env["product.product"].create({"name": "Mount"}).id, "price_unit": 100})]})
        order.action_quotation_sent()
        home = self.vega._os_home()
        self.assertEqual([t[1] for t in home["todo"]], ["Approve PO-5", "Reorder M8 bolt"])
        self.assertEqual((home["low"], home["setup"]["stock"], home["setup"]["apps"]), (1, True, False))
        self.assertEqual([s for _l, s in order._os_phases()["list"]][:3], ["done", "now", "next"])

    def test_others_are_not_changed(self):
        shop = self.env["res.partner"].create({"name": "Shop", "is_company": True, "os_supplier_type": "manufacturer"})
        user = new_test_user(self.env, "s@shop.test", groups="base.group_portal", password="portal-pass-1")
        user.partner_id.parent_id = shop
        user.partner_id.customer_rank = 0
        self.authenticate("s@shop.test", "portal-pass-1")
        self.assertNotIn('id="osa"', self.url_open("/my").text)
