from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged, new_test_user


def _form(**extra):
    vals = {"type": "manufacturer", "company": "Sri Murugan Precision", "name": "Ravi K",
            "email": "ravi@smp-test.in", "phone": "9000000001", "city": "Coimbatore",
            "what": "CNC turning, VMC", "password": "test-pass-123"}
    vals.update(extra)
    return vals


@tagged("post_install", "-at_install")
class TestSupplierOnboarding(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.os_markup_percent = 15.0
        cls.Job = cls.env["os.supplier.job"]

    def _join(self, **extra):
        self.authenticate(None, None)  # an anonymous visitor's session, for the form token
        return self.url_open("/suppliers/join/submit", data=dict(_form(**extra), csrf_token=self.csrf_token()))

    def test_public_pages_show(self):
        page = self.url_open("/suppliers/join")
        self.assertEqual(page.status_code, 200)
        self.assertIn("I sell parts from stock", page.text)
        board = self.url_open("/jobs-for-suppliers")
        self.assertIn("Sample", board.text, "sample jobs show before signing up")
        self.assertNotIn("/drawing", board.text)
        self.assertIn('href="/suppliers/join?type=manufacturer"', board.text, "visitors are sent to sign up")

    def test_manufacturer_signs_up_and_is_logged_in(self):
        res = self._join(floor="1")
        self.assertIn("/my/supplier", res.url)
        self.assertIn("Welcome to OrderShed", res.text)
        user = self.env["res.users"].search([("login", "=", "ravi@smp-test.in")])
        self.assertTrue(user._is_portal())
        company = user.partner_id.commercial_partner_id
        self.assertEqual((company.name, company.os_supplier_type, company.os_trust, company.os_is_seller, company.os_wants_floor),
                         ("Sri Murugan Precision", "manufacturer", "new", True, True))
        leads = self.env["crm.lead"].search([("partner_id", "=", company.id)])
        self.assertEqual(sorted(leads.tag_ids.mapped("name")), ["Floor interest", "Supplier sign-up"])

    def test_distributor_signup_no_floor_lead(self):
        self._join(type="distributor", company="Kovai Bearings", email="sales@kb-test.in", floor="1")
        self.authenticate("sales@kb-test.in", "test-pass-123")
        company = self.env["res.users"].search([("login", "=", "sales@kb-test.in")]).partner_id.commercial_partner_id
        self.assertEqual((company.name, company.os_supplier_type), ("Kovai Bearings", "distributor"))
        self.assertFalse(company.os_wants_floor, "Floor is offered to manufacturers")
        catalogue = self.url_open("/my/catalogue")
        self.assertIn("Your catalogue", catalogue.text, "distributors can list products straight away")

    def test_signup_checks(self):
        self.assertIn("at least 8", self._join(password="short").text)
        self.assertIn("choose what you do", self._join(type="").text)
        new_test_user(self.env, "taken@x-test.in", groups="base.group_portal", email="taken@x-test.in")
        self.assertIn("already has a login", self._join(email="taken@x-test.in").text)

    def test_trust_quote_and_award(self):
        self._join()
        self.authenticate("ravi@smp-test.in", "test-pass-123")
        supplier = self.env["res.users"].search([("login", "=", "ravi@smp-test.in")]).partner_id.commercial_partner_id
        starter = self.Job.create({"title": "Spacer", "quantity": 100, "min_trust": "new", "state": "open"})
        big = self.Job.create({"title": "Gearbox housing", "quantity": 20, "min_trust": "verified", "state": "open"})

        jobs = self.url_open("/my/jobs").text
        self.assertIn("Spacer", jobs)
        self.assertIn('href="/my/jobs/%s"' % starter.id, jobs, "each job card opens the job")
        self.assertNotIn("Gearbox housing", jobs, "new suppliers don't see bigger jobs")
        self.assertIn("/my/jobs", self.url_open("/my/jobs/%s" % big.id).url)

        supplier.action_os_verify()
        self.assertIn("Gearbox housing", self.url_open("/my/jobs").text)

        res = self.url_open("/my/jobs/%s/quote" % starter.id,
                            data={"csrf_token": self.csrf_token(), "unit_price": "40", "lead_days": "7"})
        self.assertIn("msg=sent", res.url)
        self.url_open("/my/jobs/%s/quote" % starter.id,
                      data={"csrf_token": self.csrf_token(), "unit_price": "38", "lead_days": "6"})
        quote = starter.quote_ids
        self.assertEqual(len(quote), 1, "quoting again updates the quote")
        self.assertEqual((quote.unit_price, quote.buyer_unit_price, quote.buyer_total), (38.0, 43.7, 4370.0))

        rival_co = self.env["res.partner"].create({"name": "Rival", "is_company": True, "os_supplier_type": "manufacturer"})
        rival = self.env["os.supplier.quote"].create({"job_id": starter.id, "supplier_id": rival_co.id, "unit_price": 45, "lead_days": 5})
        quote.action_award()
        self.assertEqual((starter.state, quote.state, rival.state), ("awarded", "awarded", "lost"))
        po = starter.purchase_id
        self.assertEqual((po.partner_id, po.order_line.product_qty, po.order_line.price_unit), (supplier, 100.0, 38.0))
        self.assertIn("You got this job", self.url_open("/my/jobs/%s" % starter.id).text)

    def test_samples_never_awarded(self):
        sample = self.env.ref("ordershed_supplier.sample_job_shaft")
        co = self.env["res.partner"].create({"name": "Practice shop", "is_company": True, "os_supplier_type": "manufacturer"})
        quote = self.env["os.supplier.quote"].create({"job_id": sample.id, "supplier_id": co.id, "unit_price": 90, "lead_days": 10})
        with self.assertRaises(UserError):
            quote.action_award()
