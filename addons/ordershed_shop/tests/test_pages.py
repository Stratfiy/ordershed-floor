from odoo.tests import HttpCase, tagged
from odoo.tests.common import session_store


@tagged("post_install", "-at_install")
class TestOrderShedShopPages(HttpCase):

    def test_cart_shows_waiting_line_and_po_step(self):
        website = self.env.company.website_id or self.env["website"].search([], limit=1)
        product = self.env["product.product"].create({
            "name": "Ball bearing 6204-2RS", "list_price": 92.0, "sale_ok": True, "is_published": True,
        })
        user = self.env["res.users"].create({
            "name": "R. Kulkarni", "login": "kulkarni", "password": "kulkarni-test-1",
            "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])],
        })
        user.partner_id.write({
            "street": "Plot 14, Chakan MIDC Phase 2", "city": "Pune", "zip": "410501",
            "country_id": self.env.ref("base.in").id, "state_id": self.env.ref("base.state_in_mh").id,
            "email": "stores@example.com", "phone": "+91 9800000000",
        })
        order = self.env["sale.order"].create({
            "partner_id": user.partner_id.id, "website_id": website.id,
            "order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": 240})],
        })
        self.env["os.cart.pending"].create({
            "name": "Drive shaft Ø20 × 180", "partner_id": user.partner_id.id, "order_id": order.id,
            "product_qty": 120, "reference": "your drawing",
        })
        session = self.authenticate("kulkarni", "kulkarni-test-1")
        session["sale_order_id"] = order.id
        session_store().save(session)

        cart = self.url_open("/shop/cart")
        self.assertEqual(cart.status_code, 200)
        self.assertIn("os_cart_waiting", cart.text)
        self.assertIn("Drive shaft", cart.text)
        self.assertIn("Price coming", cart.text)

        # Payment methods carry buyer-facing names
        self.assertEqual(self.env.ref("payment_custom.payment_method_pay_on_invoice").name, "Pay in 30 days")

        # The PO step: Odoo's "Extra info" checkout step, switched on and relabelled
        extra_view = self.env.ref("website_sale.extra_info")
        self.assertTrue(extra_view.active)
        arch = extra_view.get_combined_arch()
        self.assertIn("PO number", arch)
        self.assertIn("client_order_ref", arch)
        self.assertNotIn("Give us your feedback", arch)

        # Send to my manager
        self.assertIn("os_cart_approval", cart.text)
        res = self.url_open("/shop/cart/approval", data={
            "csrf_token": self.csrf_token(), "manager_email": "purchase.head@example.com", "note": "Line 3 stopper",
        })
        self.assertIn("approval=sent", res.url)
        mail = self.env["mail.mail"].search([("email_to", "=", "purchase.head@example.com")])
        self.assertEqual(len(mail), 1)
        self.assertIn("Ball bearing", mail.body_html)
        self.assertIn("access_token=", mail.body_html)
        self.assertIn("1 made-to-order", mail.body_html)
        self.assertEqual(order.os_approval_sent, 1)
        res = self.url_open("/shop/cart/approval", data={"csrf_token": self.csrf_token(), "manager_email": "not-an-email"})
        self.assertIn("approval=error", res.url)
