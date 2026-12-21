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

    def test_overseas_maker_signs_up_with_categories_and_brands(self):
        Cat = self.env["product.category"]
        top = Cat.search([("name", "=", "Sourced"), ("parent_id", "=", False)], limit=1) or Cat.create({"name": "Sourced"})
        bearings = Cat.search([("name", "=", "Bearings"), ("parent_id", "=", top.id)], limit=1) or Cat.create(
            {"name": "Bearings", "parent_id": top.id})
        other = Cat.create({"name": "Not in the catalogue"})
        korea = self.env.ref("base.kr")
        page = self.url_open("/suppliers/join")
        self.assertIn("Categories you supply", page.text)
        self.assertIn("Bearings", page.text)
        self.authenticate(None, None)
        res = self.url_open("/suppliers/join/submit", data=dict(
            _form(company="Hanil Forging", email="export@hanil-test.kr", city="Gimhae", country_id=str(korea.id),
                  gstin="KR-123-45-67890", brands="Hanil", website="hanil-test.kr"),
            categories=[str(bearings.id), str(other.id)], csrf_token=self.csrf_token()))
        self.assertIn("/my/supplier", res.url)
        company = self.env["res.users"].search([("login", "=", "export@hanil-test.kr")]).partner_id.commercial_partner_id
        self.assertEqual(company.country_id, korea)
        self.assertFalse(company.vat, "a foreign number is not stored as a GSTIN")
        self.assertEqual(company.os_registration, "KR-123-45-67890")
        self.assertEqual(company.os_brands, "Hanil")
        self.assertEqual(company.os_category_ids, bearings, "only catalogue categories are kept")
        lead = self.env["crm.lead"].search([("partner_id", "=", company.id)])
        self.assertIn("Overseas", lead.description)
        self.assertIn("Bearings", lead.description)

    def test_indian_gstin_still_checked(self):
        self.assertIn("15 letters and numbers", self._join(gstin="BAD").text)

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

    def test_supplier_questions_on_a_job(self):
        self._join()
        self._join(company="Kovai Tools", email="kt@kt-test.in", name="Siva")
        u1 = self.env["res.users"].search([("login", "=", "ravi@smp-test.in")])
        u2 = self.env["res.users"].search([("login", "=", "kt@kt-test.in")])
        s1, s2 = u1.partner_id.commercial_partner_id, u2.partner_id.commercial_partner_id
        job = self.Job.create({"title": "Flange", "quantity": 10, "state": "open"})
        # Supplier 1 asks on the job page
        self.authenticate("ravi@smp-test.in", "test-pass-123")
        res = self.url_open("/my/jobs/%s/ask" % job.id, data={"question": "Is the bore H7?", "csrf_token": self.csrf_token()})
        self.assertIn("Question sent", res.text)
        q = job.query_ids
        self.assertEqual((q.supplier_id, q.state), (s1, "open"))
        self.assertTrue(job.message_ids.filtered(lambda m: "Is the bore H7?" in (m.body or "")), "team is told")
        # Supplier 2 does not see an unanswered question from someone else
        self.assertNotIn(q, job.queries_for(s2))
        # We answer and share; supplier 1 is emailed; supplier 2 sees it without the asker's name
        q.answer = "Yes, H7. Drawing rev C."
        q.action_answer()
        mail = self.env["mail.mail"].search([("email_to", "=", "ravi@smp-test.in"), ("subject", "ilike", job.name)])
        self.assertTrue(mail and "H7. Drawing rev C." in mail.body_html)
        self.authenticate("kt@kt-test.in", "test-pass-123")
        page = self.url_open("/my/jobs/%s" % job.id).text
        self.assertIn("Drawing rev C.", page)
        self.assertNotIn("Sri Murugan", page, "shared answers never say who asked")
        # A private answer stays with the asker
        q2 = job.ask(s1, u1, "Can we use EN8 instead?")
        q2.write({"answer": "No.", "shared": False})
        q2.action_answer()
        self.assertNotIn(q2, job.queries_for(s2))
        self.assertIn(q2, job.queries_for(s1))
        # No questions once the job closes
        job.state = "closed"
        with self.assertRaises(UserError):
            job.ask(s1, u1, "Late question")

    def test_supplier_downloads_the_drawing(self):
        self._join()
        job = self.Job.create({"title": "Bracket", "quantity": 5, "state": "open", "drawing_name": "BR-1.pdf"})
        att = self.env["ir.attachment"].create({"name": "BR-1.pdf", "raw": b"%PDF-1.4 drawing"})
        job.drawing = att.raw
        self.authenticate("ravi@smp-test.in", "test-pass-123")
        res = self.url_open("/my/jobs/%s/drawing" % job.id)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.content, b"%PDF-1.4 drawing")
        self.assertIn("BR-1.pdf", res.headers.get("Content-Disposition", ""))
        self.authenticate(None, None)
        self.assertNotEqual(self.url_open("/my/jobs/%s/drawing" % job.id).content, b"%PDF-1.4 drawing", "public can't download")



@tagged("post_install", "-at_install")
class TestSellerFromWebsite(HttpCase):
    """ordershed.com/sell/ posts here; no login is made and nothing of Floor is shown."""

    def _post(self, **extra):
        vals = {"type": "manufacturer", "company": "Kyungnam Track Co", "name": "Min Park",
                "email": "sales@kt-test.kr", "phone": "+82 55 000 0000", "city": "Gimhae", "country": "South Korea",
                "registration": "KR-123-45-67890", "brands": "KT", "site": "https://kt-test.kr",
                "what": "Track links and rollers", "categories": "Construction equipment, Belts, seals and filters, Bearings",
                "page": "/sell/"}
        vals.update(extra)
        return self.url_open("/site/v1/seller", data=vals)

    def _cats(self):
        Cat = self.env["product.category"]
        made = {}
        for top_name, child in (("Spares", "Construction equipment"), ("Sourced", "Belts, seals and filters"), ("Sourced", "Bearings")):
            top = Cat.search([("name", "=", top_name), ("parent_id", "=", False)], limit=1) or Cat.create({"name": top_name})
            made[child] = Cat.search([("name", "=", child), ("parent_id", "=", top.id)], limit=1) or Cat.create(
                {"name": child, "parent_id": top.id})
        return made

    def test_overseas_seller_from_website(self):
        self._cats()
        res = self._post()
        self.assertEqual(res.json(), {"ok": True})
        company = self.env["res.partner"].search([("name", "=", "Kyungnam Track Co")])
        self.assertEqual(len(company), 1)
        self.assertEqual((company.os_supplier_type, company.os_trust, company.os_is_seller, company.country_id.code,
                          company.os_registration, company.vat, company.os_brands),
                         ("manufacturer", "new", True, "KR", "KR-123-45-67890", False, "KT"))
        self.assertEqual(sorted(company.os_category_ids.mapped("name")),
                         ["Bearings", "Belts, seals and filters", "Construction equipment"])
        self.assertFalse(self.env["res.users"].search([("login", "=", "sales@kt-test.kr")]), "no login is made")
        lead = self.env["crm.lead"].search([("partner_id", "=", company.id)])
        self.assertEqual(lead.tag_ids.mapped("name"), ["Supplier sign-up"])
        self.assertIn("No login yet", lead.description)
        self.assertIn("Overseas", lead.description)

    def test_same_email_twice_makes_one_company(self):
        first = self._post()
        self.assertEqual(first.json(), {"ok": True})
        again = self._post(company="Kyungnam Track Co 2")
        self.assertEqual(again.json(), {"ok": True, "already": True})
        found = self.env["res.partner"].search([("email", "=ilike", "sales@kt-test.kr"), ("parent_id", "=", False)])
        self.assertEqual(found.mapped("name"), ["Kyungnam Track Co"])

    def test_checks_and_robots(self):
        self.assertFalse(self._post(email="nope").json()["ok"])
        self.assertFalse(self._post(type="").json()["ok"])
        self.assertFalse(self._post(country="India", registration="123").json()["ok"], "Indian GSTIN is still checked")
        self.assertEqual(self._post(website="http://spam", company="Robot Ltd").json(), {"ok": True})
        self.assertFalse(self.env["res.partner"].search([("name", "=", "Robot Ltd")]))
        ok = self._post(country="India", registration="33ABCDE1234F1Z5", email="a@in-test.in", company="Chennai Seals")
        self.assertEqual(ok.json(), {"ok": True})
        self.assertEqual(self.env["res.partner"].search([("name", "=", "Chennai Seals")]).vat, "33ABCDE1234F1Z5")
