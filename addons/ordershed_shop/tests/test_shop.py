from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestOrderShedShop(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.buyer = cls.env["res.partner"].create({"name": "Deccan Motion Systems", "is_company": True})
        cls.contact = cls.env["res.partner"].create({"name": "R. Kulkarni", "parent_id": cls.buyer.id})
        cls.on_terms = cls.env.ref("payment.payment_provider_pay_on_invoice")
        cls.on_terms.write({"active": True, "is_published": True})
        cls.product = cls.env["product.product"].create({"name": "Ball bearing 6204-2RS", "list_price": 92.0, "sale_ok": True})

    def _available(self, partner, amount):
        return self.env["payment.provider"]._find_available_providers(
            self.env.company.id, partner.id, amount, currency_id=self.env.company.currency_id.id,
        )

    def test_terms_hidden_until_approved(self):
        self.assertNotIn(self.on_terms, self._available(self.contact, 10000))

    def test_terms_shown_within_credit(self):
        self.buyer.credit_limit = 200000
        self.buyer.action_os_approve_terms()
        self.assertTrue(self.buyer.os_terms_approved)
        self.assertEqual(self.buyer.property_payment_term_id, self.env.ref("account.account_payment_term_30days"))
        # a contact of the buyer company uses the company's approval and limit
        self.assertIn(self.on_terms, self._available(self.contact, 86765.40))

    def test_terms_hidden_over_credit(self):
        self.buyer.credit_limit = 50000
        self.buyer.action_os_approve_terms()
        self.assertNotIn(self.on_terms, self._available(self.contact, 86765.40))

    def test_terms_hidden_without_limit(self):
        self.buyer.action_os_approve_terms()
        self.assertNotIn(self.on_terms, self._available(self.buyer, 100))

    def test_stop_terms(self):
        self.buyer.credit_limit = 200000
        self.buyer.action_os_approve_terms()
        self.buyer.action_os_stop_terms()
        self.assertNotIn(self.on_terms, self._available(self.buyer, 100))

    def test_pending_line_flow(self):
        cart = self.env["sale.order"].create({"partner_id": self.contact.id})
        pending = self.env["os.cart.pending"].create({
            "name": "Motor housing, rev C", "partner_id": self.contact.id, "order_id": cart.id,
            "product_qty": 120, "reference": "OS-Q-2061",
        })
        self.assertEqual(pending.state, "pending")
        with self.assertRaises(UserError):
            pending.action_add_to_cart()
        pending.write({"price_unit": 398.0, "lead_days": 18})
        self.assertEqual(pending.state, "priced")
        pending.action_add_to_cart()
        self.assertEqual(pending.state, "added")
        line = pending.line_id
        self.assertEqual(line.order_id, cart)
        self.assertEqual(line.price_unit, 398.0)
        self.assertTrue(line.os_quoted)

    def test_quoted_price_survives_repricing(self):
        cart = self.env["sale.order"].create({
            "partner_id": self.contact.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 240})],
        })
        pending = self.env["os.cart.pending"].create({
            "name": "Motor housing, rev C", "partner_id": self.contact.id, "order_id": cart.id,
            "product_qty": 120, "price_unit": 398.0,
        })
        pending.action_add_to_cart()
        cart._recompute_prices()
        self.assertEqual(pending.line_id.price_unit, 398.0)
        # taxes changing at checkout (buyer in another state) must not reprice it either
        igst = self.env["account.tax"].create({"name": "18% IGST (test)", "amount": 18, "type_tax_use": "sale"})
        pending.product_id.taxes_id = igst
        cart._recompute_taxes()
        self.assertEqual(pending.line_id.tax_ids, igst)
        pending.line_id.product_uom_qty = 130
        self.assertEqual(pending.line_id.price_unit, 398.0)
        catalogue_line = cart.order_line.filtered(lambda l: l.product_id == self.product)
        self.assertEqual(catalogue_line.price_unit, 92.0)

    def test_pending_goes_to_new_quote_when_cart_ordered(self):
        cart = self.env["sale.order"].create({
            "partner_id": self.contact.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        cart.action_confirm()
        pending = self.env["os.cart.pending"].create({
            "name": "Drive shaft", "partner_id": self.contact.id, "order_id": cart.id,
            "product_qty": 120, "price_unit": 212.0,
        })
        pending.action_add_to_cart()
        self.assertNotEqual(pending.order_id, cart)
        self.assertEqual(pending.order_id.state, "draft")
        self.assertEqual(pending.order_id.partner_id, self.contact)
