# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import re
from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.check import CHARS, alike, gstin_ok

PDF = b"%PDF-1.4 test"


def make_gstin(state, pan):
    for c in CHARS:
        if gstin_ok("%s%s1Z%s" % (state, pan, c)):
            return "%s%s1Z%s" % (state, pan, c)


class Shop(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        if "tier.definition" in env:
            env["tier.definition"].search([]).active = False
        cls.company = env.company
        inr = env.ref("base.INR")
        if cls.company.currency_id != inr:
            inr.active = True
            cls.company.currency_id = inr
        cls.company.write({"os_prepaid": True, "os_auto_limit": 200000, "os_auto_day": 1000000, "os_offers_min": 0})
        put = env["ir.config_parameter"].set_str
        put("ordershed_vendor.on", "1")
        put("ordershed_app.on", "1")
        env.user.group_ids |= env.ref("account.group_account_manager") | env.ref("account.group_validate_bank_account") | env.ref("purchase.group_purchase_manager")
        if not env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1):
            env["account.journal"].create({"name": "Bank", "type": "bank", "code": "TBNK"})
        cls.part = env.ref("ordershed_supplier.product_made_to_drawing")
        cls.part.taxes_id = env["account.tax"].create({"name": "GST test 18", "amount": 18, "type_tax_use": "sale", "company_id": cls.company.id})
        cls.turning, cls.milling = env.ref("ordershed_vendor.process_1"), env.ref("ordershed_vendor.process_2")
        cls.vega = env["res.partner"].create({"name": "Vega Drones", "is_company": True, "customer_rank": 1})
        cls.asha = new_test_user(env, "asha@vega.test", groups="base.group_portal", password="portal-pass-1", email="asha@vega.test")
        cls.asha.partner_id.parent_id = cls.vega
        cls.mails = []
        cls.startClassPatcher(patch.object(type(env["akbar.brain"]), "_mail", lambda self, to, subject, body, reply_to=None: cls.mails.append((to, subject, str(body))) or True))

    def url_open(self, *args, **kw):
        res = super().url_open(*args, **kw)
        self.env.invalidate_all()  # the page wrote in its own environment
        return res

    def post(self, url, files=None, **data):
        return self.url_open(url, data=dict(data, csrf_token=self.csrf_token()), files=files)

    def page(self, url):
        res = self.url_open(url)
        self.assertEqual(res.status_code, 200, url)
        return res.text

    def code(self):
        return re.match(r"\d{6}", next(s for _t, s, _b in reversed(self.mails) if "code" in s))[0]

    def join(self, email="ravi@precision.test", company="Hosur Precision Works Pvt Ltd", **what):
        self.authenticate(None, None)
        self.page("/suppliers/join")
        res = self.post("/suppliers/join/submit", company=company, name="Ravi Kumar", email=email, phone="98840 00000", **(what or {"makes": "1"}))
        self.assertIn("Check your email", res.text)
        res = self.post("/suppliers/join/code", code=self.code(), password="shop-pass-12")
        self.assertIn("Your email is confirmed", res.text)
        self.authenticate(email, "shop-pass-12")  # the new login works, and the test gets the new session
        return self.env["res.users"].search([("login", "=", email)]).partner_id.commercial_partner_id

    def fill(self, pan="AABCH1234K", company="Hosur Precision Works Pvt Ltd", **work):
        """Every section, as the supplier fills it."""
        tn = self.env["res.country.state"].search([("code", "=", "TN"), ("country_id.code", "=", "IN")])
        res = self.post("/my/supplier/verify/business", legal_name=company, kind="private", gstin=make_gstin("33", pan), pan=pan, udyam="UDYAM-TN-02-0012345", size="small",
                        street="12 SIPCOT", city="Hosur", state_id=str(tn.id), zip="635126")
        self.assertIn("Saved.", res.text)
        self.post("/my/supplier/verify/work", **(work or {"makes": "1", "process": str(self.milling.id), "m_name": "Haas VF-2", "m_count": "2", "m_size": "760 x 400 x 500", "m_tol": "0.02"}))
        self.post("/my/supplier/verify/bank", holder=company, number="50100123456789", again="50100123456789", ifsc="HDFC0001234")
        res = self.url_open("/my/supplier/verify/documents", data={"csrf_token": self.csrf_token()}, files={
            "doc_gst": ("gst.pdf", PDF), "doc_pan": ("pan.pdf", PDF), "doc_cheque": ("cheque.pdf", PDF)})
        self.assertIn("Still needed: Udyam certificate", res.text)
        self.url_open("/my/supplier/verify/documents", data={"csrf_token": self.csrf_token()}, files={"doc_udyam": ("udyam.pdf", PDF)})
        self.post("/my/supplier/verify/agreement", nda="1", terms="1", agreed_by="Ravi Kumar")

    def approve(self, shop):
        check = shop._os_check()
        with self.assertRaises(UserError):
            check.action_verify()  # not before each section is passed
        with self.assertRaises(UserError):
            check._section("bank").action_ok()  # not before the account is confirmed
        check.action_confirm_bank()
        check.section_ids.filtered(lambda s: s.key != "bank").action_ok()
        check.action_verify()
        return check


@tagged("post_install", "-at_install")
class TestWholeOrder(Shop):

    def test_from_sign_up_to_last_payout(self):
        env = self.env
        # ---------------------------------------------------------------- the supplier joins and is verified
        shop = self.join()
        self.assertEqual((shop.os_trust, shop.os_makes, shop.os_is_seller), ("new", True, False))
        self.assertIn("Get verified to receive orders", self.page("/my/supplier"))
        self.fill()
        self.assertIn("Send for verification", self.page("/my/supplier"))
        self.assertIn("We are checking your details", self.post("/my/supplier/submit").text)
        check = self.approve(shop)
        self.assertNotIn("⚠", check.signals)
        self.assertEqual((shop.os_trust, shop.vat, shop.l10n_in_pan_entity_id.msme_type, check.bank_id.allow_out_payment), ("verified", check.gstin, "small", True))
        self.assertTrue(any(s == "You are verified" for _t, s, _b in self.mails))

        # ---------------------------------------------------------------- the buyer asks, the job reaches the right shop
        self.authenticate("asha@vega.test", "portal-pass-1")
        self.post("/my/requests/send", details="100 motor mounts, Al 6061", ref="PO-77")
        so = env["sale.order"].search([("partner_id", "child_of", self.vega.id)])
        job = env["os.supplier.job"].create({"title": "Motor mount", "quantity": 100, "sale_id": so.id, "markup_percent": 20, "process_id": self.turning.id,
                                             "needed_by": fields.Date.today() + timedelta(days=30), "drawing": "JVBERi0=", "drawing_name": "mount.pdf"})
        self.authenticate("ravi@precision.test", "shop-pass-12")
        job.action_open()
        self.assertNotIn("Motor mount", self.page("/my/jobs"), "this shop does not turn")
        job.write({"state": "draft", "process_id": self.milling.id})
        job.action_open()
        self.assertTrue([m for m in self.mails if m[0] == "ravi@precision.test" and "New job: Motor mount" in m[1]])
        self.assertIn("Motor mount", self.page("/my/jobs"))
        self.assertEqual(self.url_open("/my/jobs/%d/drawing" % job.id).status_code, 200)
        self.post("/my/jobs/%d/quote" % job.id, unit_price="500", lead_days="12")
        self.assertEqual(job.quote_ids.unit_price, 500)

        # ---------------------------------------------------------------- the buyer compares, chooses and pays
        job.action_os_show()
        self.authenticate("asha@vega.test", "portal-pass-1")
        offers = self.page("/my/offers/%d" % so.id)
        self.assertNotIn("Hosur", offers)
        self.post("/my/offers/%d" % so.id, **{"job_%d" % job.id: str(job.quote_ids.id)})
        so.action_os_money_received()
        po = job.purchase_id
        self.assertEqual((so.state, po.state, po.os_answer, po.os_need_material, po.os_need_report), ("sale", "purchase", "waiting", True, True))

        # ---------------------------------------------------------------- nothing is paid until the shop accepts
        Step = env["os.payout.step"]
        Step._run()
        steps = {s.kind: s for s in po.os_step_ids}
        self.assertEqual(steps["advance"].state, "waiting")
        self.authenticate("ravi@precision.test", "shop-pass-12")
        self.assertIn("accept or decline", self.page("/my/supplier"))
        text = self.page("/my/supply/%d" % po.id)
        self.assertIn("Can you take this order?", text)
        self.assertNotIn("Vega", text)
        promised = fields.Date.today() + timedelta(days=12)
        self.assertIn("Order accepted", self.post("/my/supply/%d/answer" % po.id, answer="yes", promised=str(promised)).text)
        self.assertEqual((po.os_answer, po.os_promised), ("accepted", promised))
        Step._run()
        self.assertEqual((steps["advance"].state, steps["inspected"].state), ("ready", "waiting"))
        self.assertIn("Being paid", self.page("/my/payouts"))
        steps["advance"].utr = "UTR1001"
        steps["advance"].action_mark_paid()
        text = self.page("/my/payouts")
        self.assertIn("UTR1001", text)
        self.assertIn("/my/payouts/advice/%d.pdf" % steps["advance"].payment_id.id, text)
        self.assertEqual(self.url_open("/my/payouts/advice/%d.pdf" % steps["advance"].payment_id.id).status_code, 200)

        # ---------------------------------------------------------------- making, a delay, certificates
        self.post("/my/supply/%d/update" % po.id, step="started")
        self.assertEqual(so.os_path()["key"], "making")
        later = fields.Date.today() + timedelta(days=15)
        self.post("/my/supply/%d/update" % po.id, step="problem", note="Spindle down", expected=str(later))
        self.assertEqual(po.os_promised, later)
        self.assertIn("problem or delay", so.os_path()["problem"])
        self.assertIn("Create a shipment", self.post("/my/supply/%d/update" % po.id, step="sent").text)
        self.post("/my/supply/%d/update" % po.id, step="made")
        self.assertFalse(so.os_path()["problem"])
        line = po.order_line
        box = {"b_contents": "Motor mounts", "b_qty": "100", "b_weight": "14", "b_l": "40", "b_w": "30", "b_h": "20"}
        self.assertIn("Upload these before shipping: Material test certificate, Inspection report", self.post("/my/supply/%d/ship" % po.id, **{"qty_%d" % line.id: "100"}, **box).text)
        self.assertIn("PDF, JPG or PNG", self.post("/my/supply/%d/file" % po.id, files={"files": ("virus.pdf", b"MZ not a pdf")}, kind="material").text)
        self.post("/my/supply/%d/file" % po.id, files={"files": ("Hosur-MTC.pdf", PDF)}, kind="material", ref="Heat 4471")
        self.post("/my/supply/%d/file" % po.id, files={"files": ("report.pdf", PDF)}, kind="inspection", ref="IR-1")
        mtc, report = po.os_file_ids
        report.note = "Bore size is missing"
        report.action_fix()
        self.assertIn("Bore size is missing", self.page("/my/supply/%d" % po.id))
        self.assertEqual(po._os_missing_files(), ["Inspection report"])
        self.post("/my/supply/%d/file" % po.id, files={"files": ("report2.pdf", PDF)}, kind="inspection", ref="IR-1b")
        self.assertEqual(len(po.os_file_ids), 2)
        po.os_file_ids.action_ok()

        # ---------------------------------------------------------------- shipment with labels
        self.assertIn("at most 100", self.post("/my/supply/%d/ship" % po.id, **{"qty_%d" % line.id: "120"}, **box).text)
        self.assertIn("is ready", self.post("/my/supply/%d/ship" % po.id, **{"qty_%d" % line.id: "100"}, **box).text)
        ship = po.os_shipment_ids
        self.assertEqual((ship.state, ship.weight, line._os_to_ship()), ("packed", 14, 0))
        for what in ("labels", "packing"):
            res = self.url_open("/my/supply/shipment/%d/%s.pdf" % (ship.id, what))
            self.assertEqual((res.status_code, res.headers["Content-Type"]), (200, "application/pdf"))
        self.assertIn("transporter", self.post("/my/supply/shipment/%d" % ship.id, do="send", carrier="VRL").text)
        self.post("/my/supply/shipment/%d" % ship.id, do="send", carrier="VRL", tracking="LR-5521", vehicle="tn70ab1234", eta=str(later))
        receipt = po.picking_ids
        self.assertEqual((ship.state, receipt.os_carrier, receipt.os_tracking_ref, receipt.os_carton_count), ("sent", "VRL", "LR-5521", 1))
        self.assertEqual(so.os_path()["key"], "testing")

        # ---------------------------------------------------------------- our team receives and inspects
        self.move(receipt)
        self.assertEqual(ship.state, "received")
        env["os.inspection"].create({"sale_id": so.id, "purchase_id": po.id, "supplier_id": shop.id, "line_ids": [Command.create({"characteristic": "Bore", "result": "pass"})]})
        Step._run()
        self.assertEqual(steps["inspected"].state, "ready")
        steps["inspected"].action_mark_paid()

        # ---------------------------------------------------------------- the invoice
        po.order_line.tax_ids = False
        res = self.post("/my/supply/%d/invoice" % po.id, files={"invoice_file": ("inv.pdf", PDF)}, number="HPW/26-27/091", date=str(fields.Date.today()), total="50000")
        self.assertIn("Invoice sent", res.text)
        bill = po.invoice_ids
        self.assertEqual((bill.state, bill.ref), ("draft", "HPW/26-27/091"))
        bill.action_post()

        # ---------------------------------------------------------------- the buyer sees the certificate, not the shop, and says it arrived
        self.authenticate("asha@vega.test", "portal-pass-1")
        mtc_url = "/my/orders/%d/documents/file/%d" % (so.id, mtc.id)
        self.assertEqual(self.url_open(mtc_url).status_code, 404, "not shown until our team switches it on")
        mtc.action_share()
        res = self.url_open(mtc_url)
        self.assertEqual((res.status_code, res.content), (200, PDF))
        self.assertNotIn("Hosur", res.headers["Content-Disposition"])
        text = self.page(so.get_portal_url())
        self.assertIn("Material test certificate", text)
        self.assertNotIn("Hosur", text)
        self.assertNotIn("Did your parts arrive?", text)
        delivery = so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")
        self.move(delivery)
        self.assertEqual(so.os_path()["key"], "shipped")
        self.assertIn("Did your parts arrive?", self.page(so.get_portal_url()))
        self.assertIn("Thank you", self.post("/my/orders/%d/says" % so.id, step="delivered").text)
        self.assertEqual(so.os_path()["key"], "delivered")

        # ---------------------------------------------------------------- the last payout closes the order for the shop
        Step._run()
        self.assertEqual(steps["accepted"].state, "ready", steps["accepted"].why)
        steps["accepted"].action_mark_paid()
        self.assertEqual(sum(po.os_step_ids.mapped("amount")), 50000)
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        self.authenticate("ravi@precision.test", "shop-pass-12")
        self.assertEqual([s for _k, _l, s in po._os_stage()], ["done"] * 6)
        self.assertEqual({r["group"] for r in shop._os_payouts()["rows"]}, {"paid"})
        self.assertIn("50,000", self.page("/my/supplier"))

    def move(self, picking):
        picking.action_assign()
        for m in picking.move_ids:
            m.quantity = m.product_uom_qty
            m.picked = True
        picking._action_done()
        self.assertEqual(picking.state, "done")


@tagged("post_install", "-at_install")
class TestRules(Shop):

    def test_numbers(self):
        self.assertTrue(gstin_ok("27AAPFU0939F1ZV"))
        self.assertFalse(gstin_ok("27AAPFU0939F1ZW"))
        self.assertFalse(gstin_ok("99999"))
        self.assertTrue(alike("Hosur Precision Works Pvt Ltd", "M/S HOSUR PRECISION WORKS PRIVATE LIMITED"))
        self.assertFalse(alike("Hosur Precision Works", "Ravi Kumar"))

    def test_code_is_needed(self):
        self.authenticate(None, None)
        self.page("/suppliers/join")
        self.post("/suppliers/join/submit", company="X Works", name="X", email="x@works.test", phone="1", makes="1")
        for _n in range(5):
            self.assertIn("not right", self.post("/suppliers/join/code", code="000000" if self.code() != "000000" else "111111", password="shop-pass-12").text)
        self.assertIn("Too many tries", self.post("/suppliers/join/code", code=self.code(), password="shop-pass-12").text)
        self.assertFalse(self.env["res.users"].search([("login", "=", "x@works.test")]))
        self.post("/suppliers/join/code", again="1")
        self.assertIn("at least 8", self.post("/suppliers/join/code", code=self.code(), password="short").text)
        self.assertIn("confirmed", self.post("/suppliers/join/code", code=self.code(), password="shop-pass-12").text)
        self.authenticate(None, None)
        self.page("/suppliers/join")
        self.assertIn("already has a login", self.post("/suppliers/join/submit", company="X", name="X", email="X@works.test", phone="1", makes="1").text)

    def test_mistakes_are_caught(self):
        shop = self.join()
        tn = self.env["res.country.state"].search([("code", "=", "TN"), ("country_id.code", "=", "IN")])
        good = {"legal_name": "H", "kind": "private", "gstin": make_gstin("33", "AABCH1234K"), "pan": "AABCH1234K", "street": "1", "city": "Hosur", "state_id": str(tn.id), "zip": "635126"}
        for change, words in (({"gstin": good["gstin"][:-1] + ("A" if good["gstin"][-1] != "A" else "B")}, "typing mistake"), ({"pan": "AABCX1234K"}, "not the one inside"),
                              ({"zip": "12"}, "6 digits"), ({"udyam": "123"}, "UDYAM-TN")):
            self.assertIn(words, self.post("/my/supplier/verify/business", **dict(good, **change)).text)
        self.assertIn("not the same", self.post("/my/supplier/verify/bank", holder="H", number="50100123456789", again="50100123456788", ifsc="HDFC0001234").text)
        self.assertIn("Choose the processes", self.post("/my/supplier/verify/work", makes="1").text)
        self.assertIn("Please finish first", self.post("/my/supplier/submit").text)
        self.assertEqual(shop._os_check().state, "draft")

    def test_sent_back_and_bank_change(self):
        shop = self.join()
        self.fill()
        self.post("/my/supplier/submit")
        check = shop._os_check()
        doc = check._section("documents")
        doc.action_fix()
        with self.assertRaises(UserError):
            check.action_send_back()  # needs a reason
        doc.note = "The PAN photo is blurred"
        check.action_send_back()
        self.assertIn("The PAN photo is blurred", self.page("/my/supplier/verify/documents"))
        self.url_open("/my/supplier/verify/documents", data={"csrf_token": self.csrf_token()}, files={"doc_pan": ("pan.png", b"\x89PNG....")})
        self.assertEqual(check.state, "submitted", "sent again by itself once nothing is left")
        self.approve(shop)
        # a changed account can't be paid until a person confirms it again
        self.post("/my/supplier/verify/bank", holder="Someone Else", number="999988887777", again="999988887777", ifsc="HDFC0001234")
        self.assertEqual((check.state, check.bank_id.allow_out_payment, shop.os_trust), ("submitted", False, "verified"))
        self.assertIn("⚠ Account holder", check.signals)
        self.assertNotIn("999988887777", self.page("/my/supplier/verify/bank"))

    def test_no_drawing_before_the_agreement(self):
        self.join()
        self.env["res.users"].search([("login", "=", "ravi@precision.test")]).partner_id.commercial_partner_id.os_process_ids = self.milling
        job = self.env["os.supplier.job"].create({"title": "Flange", "quantity": 5, "state": "open", "process_id": self.milling.id, "drawing": "JVBERi0=", "drawing_name": "f.pdf"})
        self.assertIn("accept the agreement", self.page("/my/jobs/%d" % job.id))
        self.assertIn("accept the agreement", self.url_open("/my/jobs/%d/drawing" % job.id).text)
        self.post("/my/jobs/%d/quote" % job.id, unit_price="10", lead_days="3")
        self.assertFalse(job.quote_ids)

    def test_award_needs_verification(self):
        shop = self.join()
        job = self.env["os.supplier.job"].create({"title": "Flange", "quantity": 5, "state": "open"})
        quote = self.env["os.supplier.quote"].create({"job_id": job.id, "supplier_id": shop.id, "unit_price": 10, "lead_days": 3})
        with self.assertRaises(UserError):
            quote.action_award()

    def test_shops_see_only_their_own(self):
        shop = self.join()
        self.fill()
        self.post("/my/supplier/submit")
        self.approve(shop)
        po = self.env["purchase.order"].create({"partner_id": shop.id, "order_line": [Command.create({"product_id": self.part.id, "name": "Secret bracket", "product_qty": 3, "price_unit": 100})]})
        po.button_confirm()
        po._os_accept(fields.Date.today(), shop)
        f = self.env["os.vendor.file"].create({"purchase_id": po.id, "kind": "photo", "name": "a.pdf", "file": "JVBERi0="})
        ship = self.env["os.vendor.shipment"]._make(po, {po.order_line.id: 1}, [{"contents": "x"}])
        doc = shop._os_check().doc_ids[:1]
        self.join(email="other@shop.test", company="Other Shop")
        self.assertNotIn("Secret bracket", self.page("/my/supply"))
        self.assertNotIn("Secret bracket", self.url_open("/my/supply/%d" % po.id).text)
        for url in ("/my/supply/file/%d" % f.id, "/my/supply/shipment/%d/labels.pdf" % ship.id, "/my/supplier/doc/%d" % doc.id):
            self.assertEqual(self.url_open(url).status_code, 404, url)
        self.post("/my/supply/%d/update" % po.id, step="started")
        self.post("/my/supply/shipment/%d" % ship.id, do="send", carrier="X", tracking="1")
        self.assertEqual((len(po.os_update_ids), ship.state), (0, "packed"))
        self.authenticate("asha@vega.test", "portal-pass-1")
        self.assertNotIn("Secret bracket", self.url_open("/my/supply/%d" % po.id).text)

    def test_catalogue_stock_order_and_decline(self):
        shop = self.join(email="meena@bearings.test", company="Meena Bearings", sells="1")
        self.fill(pan="AABCM1234K", company="Meena Bearings", sells="1", brands="SKF")
        self.post("/my/supplier/submit")
        self.approve(shop)
        self.post("/my/catalogue/save", name="Ball bearing 6204", part_number="MB-6204", hsn="84821011", price="78", moq="1", lead_days="2", stock_qty="100", min_stock="60")
        item = shop.os_listing_ids
        item.action_approve()
        self.post("/my/catalogue/%d/move" % item.id, kind="added", qty="50", note="New lot")
        self.assertIn("Only 150 are in stock", self.post("/my/catalogue/%d/move" % item.id, kind="removed", qty="500").text)
        self.assertEqual((item.stock_qty, item.low), (150, False))
        so = self.env["sale.order"].create({"partner_id": self.asha.partner_id.id, "order_line": [Command.create({"product_id": item.product_tmpl_id.product_variant_id.id, "product_uom_qty": 100})]})
        so.action_confirm()
        self.assertEqual((item.stock_qty, item.low), (50, True))
        self.assertIn("Sold on OrderShed", self.page("/my/catalogue/%d/history" % item.id))
        po = self.env["purchase.order"].search([("partner_id", "=", shop.id)])
        po.button_confirm()
        self.assertEqual((po.os_answer, po.os_need_material), ("waiting", False))
        self.assertIn("Declined", self.post("/my/supply/%d/answer" % po.id, answer="no", why="Damaged in store").text)
        self.assertEqual((item.stock_qty, item.move_ids[:1].kind, po.os_answer), (150, "returned", "declined"))
        self.assertTrue(po.activity_ids.filtered(lambda a: "find another shop" in a.summary))

    def test_part_shipments(self):
        shop = self.join()
        self.fill()
        self.post("/my/supplier/submit")
        self.approve(shop)
        po = self.env["purchase.order"].create({"partner_id": shop.id, "order_line": [Command.create({"product_id": self.part.id, "name": "Bracket", "product_qty": 10, "price_unit": 100})]})
        po.button_confirm()
        me = shop.child_ids[:1]
        po._os_accept(fields.Date.today(), me)
        Ship = self.env["os.vendor.shipment"]
        one = Ship._make(po, {po.order_line.id: 4}, [{"contents": "Brackets"}])
        with self.assertRaises(UserError):
            Ship._make(po, {po.order_line.id: 7}, [{"contents": "Brackets"}])
        one._send({"carrier": "VRL", "tracking": "1"}, me)
        two = Ship._make(po, {po.order_line.id: 6}, [{"contents": "Brackets"}])
        two._cancel()
        self.assertEqual(po.order_line._os_to_ship(), 6)
        receipt = po.picking_ids
        receipt.move_ids.quantity = 4
        receipt.move_ids.picked = True
        receipt.with_context(skip_backorder=True)._action_done()
        self.assertEqual(one.state, "received")

    def test_old_advance_waits_too(self):
        """Orders without milestones are paid through the weekly batch. The same two rules hold there."""
        self.company.os_prepaid = False
        shop = self.join()
        self.fill()
        self.post("/my/supplier/submit")
        self.approve(shop)
        po = self.env["purchase.order"].create({"partner_id": shop.id, "os_advance_percent": 30, "order_line": [Command.create({"product_id": self.part.id, "product_qty": 10, "price_unit": 100})]})
        po.button_confirm()
        self.assertEqual(po.os_advance_state, "none")
        po._os_accept(fields.Date.today(), shop)
        self.assertEqual(po.os_advance_state, "due")
        batch = self.env["os.payout.batch"].create({"date": fields.Date.today(), "journal_id": self.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", self.company.id)], limit=1).id})
        batch.action_fill()
        self.assertIn(po, batch.line_ids.purchase_id)
        shop.bank_ids.allow_out_payment = False
        with self.assertRaises(UserError):
            batch.action_approve()

    def test_home_shows_jobs_and_pause(self):
        shop = self.join()
        self.fill()
        self.post("/my/supplier/submit")
        self.approve(shop)
        text = self.page("/my/supplier")
        self.assertIn("Jobs open for you", text)
        self.assertIn("Take new jobs again", self.post("/my/supplier/pause").text)
        self.assertTrue(shop.os_paused)

    def test_switched_off_nothing_changes(self):
        self.env["ir.config_parameter"].set_str("ordershed_vendor.on", "0")
        self.authenticate(None, None)
        self.assertIn("Choose a password", self.page("/suppliers/join"))
        shop = self.env["res.partner"].create({"name": "Old Shop", "is_company": True, "os_supplier_type": "manufacturer", "os_trust": "verified"})
        user = new_test_user(self.env, "old@shop.test", groups="base.group_portal", password="portal-pass-1")
        user.partner_id.parent_id = shop
        self.authenticate("old@shop.test", "portal-pass-1")
        self.assertNotIn('id="osa"', self.page("/my/supplier"))
        po = self.env["purchase.order"].create({"partner_id": shop.id, "order_line": [Command.create({"product_id": self.part.id, "product_qty": 1, "price_unit": 1})]})
        po.button_confirm()
        self.assertFalse(po.os_answer)
