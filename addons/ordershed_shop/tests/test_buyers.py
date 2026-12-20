from odoo.tests import HttpCase, tagged


def _form(**extra):
    vals = {"company": "Test Motors Pvt Ltd", "name": "Priya S", "email": "priya@tm-test.in", "phone": "9000000002",
            "city": "Chennai", "gstin": "", "password": "buyer-pass-123"}
    vals.update(extra)
    return vals


@tagged("post_install", "-at_install")
class TestBuyerOnboarding(HttpCase):

    def _join(self, **extra):
        self.authenticate(None, None)
        return self.url_open("/buyers/join/submit", data=dict(_form(**extra), csrf_token=self.csrf_token()))

    def test_join_page(self):
        page = self.url_open("/buyers/join")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Buy on OrderShed", page.text)
        self.assertIn("India", page.text)

    def test_buyer_signs_up_and_sends_a_requirement(self):
        res = self._join()
        self.assertIn("/my/requests", res.url)
        self.assertIn("Welcome to OrderShed", res.text)
        user = self.env["res.users"].search([("login", "=", "priya@tm-test.in")])
        self.assertTrue(user._is_portal())
        company = user.partner_id.commercial_partner_id
        self.assertEqual((company.name, company.customer_rank > 0, company.country_id.code), ("Test Motors Pvt Ltd", True, "IN"))
        self.assertTrue(self.env["crm.lead"].search([("partner_id", "=", company.id), ("tag_ids.name", "=", "Buyer sign-up")]))
        # Send a requirement with a drawing (a fresh session, as a browser would have after sign-up)
        self.authenticate("priya@tm-test.in", "buyer-pass-123")
        res = self.url_open("/my/requests/send", data={
            "details": "120 motor housings, drawing attached, Al 6061-T6", "ref": "RFQ-77", "needed_by": "2027-02-15",
            "csrf_token": self.csrf_token()}, files={"files": ("MH-12 rev C.pdf", b"%PDF-1.4 test", "application/pdf")})
        self.assertIn("Requirement sent", res.text)
        so = self.env["sale.order"].search([("partner_id", "=", user.partner_id.id), ("os_from_portal", "=", True)])
        self.assertEqual(len(so), 1)
        self.assertEqual(so.client_order_ref, "RFQ-77")
        if "os_requirement" in so._fields:
            self.assertIn("motor housings", so.os_requirement)
        atts = self.env["ir.attachment"].search([("res_model", "=", "sale.order"), ("res_id", "=", so.id)])
        self.assertEqual(atts.mapped("name"), ["MH-12 rev C.pdf"])
        self.assertTrue(so.activity_ids.filtered(lambda a: a.summary == "Quote this requirement"))
        self.assertIn(so.name, self.url_open("/my/requests").text)
        self.assertIn("Send a requirement", self.url_open("/my").text)

    def test_checks(self):
        self.assertIn("at least 8", self._join(password="short").text)
        self.assertIn("15 letters", self._join(gstin="123").text)
        self._join()
        self.assertIn("already has a login", self._join().text)
        # Wrong file type is refused, nothing is created
        self.authenticate("priya@tm-test.in", "buyer-pass-123")
        res = self.url_open("/my/requests/send", data={"details": "x", "csrf_token": self.csrf_token()},
                            files={"files": ("run.exe", b"MZ", "application/octet-stream")})
        self.assertIn("isn't accepted", res.text)
        self.assertFalse(self.env["sale.order"].search([("client_order_ref", "=", False), ("os_from_portal", "=", True),
                                                       ("partner_id.email", "=", "priya@tm-test.in")]))
