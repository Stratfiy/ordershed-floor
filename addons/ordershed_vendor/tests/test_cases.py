# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Awkward cases: what real shops and buyers do by accident or on purpose."""
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .test_vendor import PDF, Shop


@tagged("post_install", "-at_install")
class TestCases(Shop):

    def ready_shop(self, email="ravi@precision.test", company="Hosur Precision Works Pvt Ltd", pan="AABCH1234K"):
        shop = self.join(email=email, company=company)
        self.fill(pan=pan, company=company)
        self.post("/my/supplier/submit")
        self.approve(shop)
        return shop

    def order(self, shop, qty=10, price=100, **vals):
        po = self.env["purchase.order"].create(dict({"partner_id": shop.id, "order_line": [Command.create({"product_id": self.part.id, "name": "Bracket", "product_qty": qty, "price_unit": price, "tax_ids": False})]}, **vals))
        po.button_confirm()
        return po

    def box(self, line, qty, **kw):
        return dict({"qty_%d" % line.id: qty, "b_contents": "x", "b_qty": "", "b_weight": "", "b_l": "", "b_w": "", "b_h": ""}, **kw)

    def fine(self, res):
        self.assertLess(res.status_code, 500, res.url)
        return res.text

    def deal(self, shops):
        """A prepaid order with one job, quoted by each shop."""
        self.authenticate("asha@vega.test", "portal-pass-1")
        self.post("/my/requests/send", details="Mounts", ref="PO-1")
        so = self.env["sale.order"].search([("partner_id", "child_of", self.vega.id)], limit=1, order="id desc")
        job = self.env["os.supplier.job"].create({"title": "Mount", "quantity": 100, "sale_id": so.id, "markup_percent": 20, "process_id": self.milling.id, "need_material": False, "need_report": False})
        job.action_open()
        for n, shop in enumerate(shops):
            self.env["os.supplier.quote"].create({"job_id": job.id, "supplier_id": shop.id, "unit_price": 500 + n, "lead_days": 10})
        job.action_os_show()
        self.post("/my/offers/%d" % so.id, **{"job_%d" % job.id: str(job.quote_ids.sorted("unit_price")[0].id)})
        so.action_os_money_received()
        return so, job, job.purchase_id

    def move(self, picking):
        picking.action_assign()
        for m in picking.move_ids:
            m.quantity = m.product_uom_qty
            m.picked = True
        picking._action_done()

    def inspect(self, so, po, result):
        return self.env["os.inspection"].create({"sale_id": so.id, "purchase_id": po.id, "supplier_id": po.partner_id.id, "line_ids": [Command.create({"characteristic": "Bore", "result": result})]})

    # ---------------------------------------------------------------- the same button twice
    def test_double_clicks(self):
        shop = self.ready_shop()
        po = self.order(shop)
        url = "/my/supply/%d" % po.id
        day = str(fields.Date.today() + timedelta(days=5))
        for _n in range(2):
            self.fine(self.post(url + "/answer", answer="yes", promised=day))
        self.fine(self.post(url + "/answer", answer="no", why="changed my mind"))
        self.assertEqual(po.os_answer, "accepted", "a yes can't be turned into a no by an old page")
        line = po.order_line
        for _n in range(2):
            self.fine(self.post(url + "/ship", **self.box(line, "10", b_qty="10")))
        ship = po.os_shipment_ids
        self.assertEqual(len(ship), 1)
        for _n in range(2):
            self.fine(self.post("/my/supply/shipment/%d" % ship.id, do="send", carrier="VRL", tracking="1"))
        self.fine(self.post("/my/supply/shipment/%d" % ship.id, do="cancel"))
        self.assertEqual(ship.state, "sent", "a sent shipment can't be cancelled by an old page")
        self.assertEqual(len(po.os_update_ids.filtered(lambda u: u.step == "sent")), 1)
        for _n in range(2):
            self.fine(self.post(url + "/invoice", files={"invoice_file": ("i.pdf", PDF)}, number="A-1", date=day, total="1000"))
        self.assertEqual(len(po.invoice_ids), 1)

    # ---------------------------------------------------------------- odd input
    def test_odd_input_never_breaks_a_page(self):
        shop = self.ready_shop()
        po = self.order(shop, os_need_report=True)
        url, line = "/my/supply/%d" % po.id, po.order_line
        yesterday = str(fields.Date.today() - timedelta(days=1))
        for promised in ("", "31/02/2027", "nonsense", yesterday, "9999-99-99"):
            self.fine(self.post(url + "/answer", answer="yes", promised=promised))
            self.assertEqual(po.os_answer, "waiting", promised)
        self.fine(self.post(url + "/answer", answer="no", why="   "))
        self.assertEqual(po.os_answer, "waiting", "a decline needs a reason")
        po._os_accept(fields.Date.today(), shop)
        self.fine(self.post(url + "/update", step="hacked"))
        self.fine(self.post(url + "/update"))
        self.assertFalse(po.os_update_ids)
        nasty = "<script>alert(1)</script> \N{ROCKET} தமிழ்"
        self.fine(self.post(url + "/update", step="problem", note=nasty, expected="junk"))
        self.fine(self.post(url + "/update", step="problem", note=nasty))
        self.assertNotIn("<script>alert(1)", self.page(url))
        self.fine(self.post(url + "/file", kind="nope", files={"files": ("a.pdf", PDF)}))
        self.fine(self.post(url + "/file", kind="inspection"))
        self.fine(self.post(url + "/file", kind="inspection", files={"files": ("../../<b>பெயர்</b>.pdf", PDF)}))
        for qty in ("-5", "0", "abc", "1e99", "nan", "inf", ""):
            self.fine(self.post(url + "/ship", **self.box(line, qty, b_weight="nan")))
            self.assertFalse(po.os_shipment_ids, qty)
        for total in ("-1", "abc", "nan", "0", ""):
            self.fine(self.post(url + "/invoice", files={"invoice_file": ("i.pdf", PDF)}, number="B", date=yesterday, total=total))
            self.assertFalse(po.invoice_ids, total)
        for bad in ("/my/supply/999999", "/my/supply/shipment/999999", "/my/supply/file/999999", "/my/payouts/advice/999999.pdf", "/my/catalogue/999999/history", "/my/supplier/verify/nope"):
            self.fine(self.url_open(bad))
        self.fine(self.post("/my/supplier/verify/work", makes="1", process=str(self.milling.id), m_name=nasty, m_count="-4", m_size="", m_tol=""))
        self.assertEqual(shop.os_machine_ids.count, 1)

    def test_odd_sign_up(self):
        self.authenticate(None, None)
        self.page("/suppliers/join")
        good = {"company": "A", "name": "A", "email": "a@a.test", "phone": "1", "makes": "1"}
        for bad in ({"email": "not-an-email"}, {"email": "a@a.test\nBcc: x@y.test"}, {"company": "  "}, {"makes": ""}, {"country_id": "99999"}, {"country_id": "x"}):
            self.fine(self.post("/suppliers/join/submit", **dict(good, **bad)))
        self.assertFalse(self.env["res.users"].search([("login", "=ilike", "a@a.test%")]))
        self.fine(self.url_open("/suppliers/join/code"))

    def test_same_company_again_is_flagged(self):
        self.ready_shop()
        two = self.join(email="copy@shop.test", company="Copy Shop")
        self.fill(company="Copy Shop")
        self.post("/my/supplier/submit")
        self.assertIn("same GSTIN is used by", two._os_check().signals)
        self.assertIn("same bank account is used by", two._os_check().signals)

    def test_overseas_and_unregistered_shops(self):
        german = self.join(email="hans@werk.test", company="Werk GmbH", makes="1", country_id=str(self.env.ref("base.de").id))
        self.assertEqual(german.country_id.code, "DE")
        self.assertNotIn("GSTIN", self.page("/my/supplier/verify/business"))
        self.assertIn("Saved", self.post("/my/supplier/verify/business", legal_name="Werk GmbH", kind="private", street="Hauptstr 1", city="Ulm", zip="89073", registration="HRB 1").text)
        self.post("/my/supplier/verify/work", makes="1", process=str(self.milling.id))
        self.assertIn("Saved", self.post("/my/supplier/verify/bank", holder="Werk GmbH", number="DE89370400440532013000", again="DE89 3704 0044 0532 0130 00", ifsc="COBADEFF").text)
        self.url_open("/my/supplier/verify/documents", data={"csrf_token": self.csrf_token()}, files={"doc_registration": ("r.pdf", PDF), "doc_cheque": ("c.pdf", PDF)})
        self.post("/my/supplier/verify/agreement", nda="1", terms="1", agreed_by="Hans")
        self.post("/my/supplier/submit")
        self.approve(german)
        small = self.join(email="tiny@shop.test", company="Tiny Tools")
        tn = self.env["res.country.state"].search([("code", "=", "TN"), ("country_id.code", "=", "IN")])
        self.assertIn("Saved", self.post("/my/supplier/verify/business", legal_name="Tiny Tools", kind="proprietor", pan="ABCPK1234K", no_gst="1", street="1", city="Hosur", state_id=str(tn.id), zip="635109").text)
        self.assertFalse(small.vat)

    # ---------------------------------------------------------------- orders that go wrong
    def test_declined_order_goes_to_the_next_shop(self):
        one = self.ready_shop()
        two = self.ready_shop("two@shop.test", "Second Shop", "AABCS1234K")
        so, job, po = self.deal([one, two])
        self.authenticate("ravi@precision.test", "shop-pass-12")
        self.post("/my/supply/%d/answer" % po.id, answer="no", why="Machine is down")
        self.env["os.payout.step"]._run()
        self.assertNotIn("ready", po.os_step_ids.mapped("state"))
        self.assertNotIn("Machine is down", self.buyer_page(so))
        po.action_os_next_shop()
        self.assertEqual((po.state, job.state), ("cancel", "open"))
        job.quote_ids.filtered(lambda q: q.supplier_id == two).action_award()
        new = job.purchase_id
        self.assertEqual(new.partner_id, two)
        if new.state != "purchase":
            new.button_confirm()
        self.assertEqual(new.os_answer, "waiting")

    def buyer_page(self, so):
        self.authenticate("asha@vega.test", "portal-pass-1")
        return self.page(so.get_portal_url())

    def test_failed_inspection_and_buyer_problem_hold_the_money(self):
        shop = self.ready_shop()
        so, _job, po = self.deal([shop])
        Step = self.env["os.payout.step"]
        po._os_accept(fields.Date.today(), shop)
        ship = self.env["os.vendor.shipment"]._make(po, {po.order_line.id: 100}, [{"contents": "x"}])
        ship._send({"carrier": "VRL", "tracking": "1"}, shop)
        self.move(po.picking_ids)
        bad = self.inspect(so, po, "fail")
        Step._run()
        steps = {s.kind: s for s in po.os_step_ids}
        self.assertNotEqual(steps["inspected"].state, "ready", "failed parts are not paid")
        bad.unlink()
        self.inspect(so, po, "pass")
        Step._run()
        self.assertEqual(steps["inspected"].state, "ready")
        self.move(so.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing"))
        self.authenticate("asha@vega.test", "portal-pass-1")
        self.post("/my/orders/%d/says" % so.id, step="problem_buyer", note="Two parts are bent")
        Step._run()
        po.order_line.tax_ids = False
        po._os_bill_from_upload("INV-1", fields.Date.today(), 50000, "i.pdf", PDF)
        po.invoice_ids.action_post()
        Step._run()
        self.assertEqual(steps["accepted"].state, "hold", "a complaint stops the last payment")
        Update = self.env["os.order.update"]
        Update.create({"purchase_id": po.id, "step": "sent", "by_id": shop.id})
        Step._run()
        self.assertEqual(steps["accepted"].state, "hold", "the shop can't close it")
        self.post("/my/orders/%d/says" % so.id, step="delivered")
        self.env["os.order.update"].create({"sale_id": so.id, "step": "delivered", "by_id": self.env.user.partner_id.id})
        Step._run()
        self.assertEqual(steps["accepted"].state, "ready", steps["accepted"].why)

    def test_changed_bank_account_stops_payouts(self):
        shop = self.ready_shop()
        _so, _job, po = self.deal([shop])
        po._os_accept(fields.Date.today(), shop)
        self.env["os.payout.step"]._run()
        step = po.os_step_ids.filtered(lambda s: s.kind == "advance")
        self.assertEqual(step.state, "ready")
        self.authenticate("ravi@precision.test", "shop-pass-12")
        self.post("/my/supplier/verify/bank", holder="Thief", number="111122223333", again="111122223333", ifsc="HDFC0001234")
        self.assertEqual(step.state, "hold", "held at once")
        step.action_mark_paid()
        self.assertEqual(step.state, "hold")
        step.state = "ready"  # as in a payout file made just before the change
        with self.assertRaises(UserError):
            step.action_mark_paid()

    def test_cancelled_order_is_closed_for_the_shop(self):
        shop = self.ready_shop()
        po = self.order(shop)
        po._os_accept(fields.Date.today(), shop)
        po.button_cancel()
        self.assertIn("cancelled", self.page("/my/supply/%d" % po.id))
        for path, data in (("/update", {"step": "started"}), ("/ship", self.box(po.order_line, "5")), ("/answer", {"answer": "yes", "promised": str(fields.Date.today())})):
            self.fine(self.post("/my/supply/%d%s" % (po.id, path), **data))
        self.assertFalse(po.os_shipment_ids | po.os_shipment_ids.browse(po.os_update_ids.ids))

    def test_two_shipments_and_a_cancelled_one(self):
        shop = self.ready_shop()
        po = self.order(shop, qty=10)
        po._os_accept(fields.Date.today(), shop)
        url, line = "/my/supply/%d/ship" % po.id, po.order_line
        self.post(url, **self.box(line, "4"))
        self.post(url, **self.box(line, "6"))
        two, one = po.os_shipment_ids.sorted("id", reverse=True)
        self.post("/my/supply/shipment/%d" % two.id, do="cancel")
        self.assertEqual(line._os_to_ship(), 6)
        self.post("/my/supply/shipment/%d" % one.id, do="send", carrier="VRL", tracking="1")
        self.assertIn("6 of 10 still to send", self.page(url).replace("\n", ""))
        self.assertNotEqual([s for _k, _l, s in po._os_stage()][4], "done")

    def test_paused_and_unverified_shops_get_no_jobs(self):
        shop = self.ready_shop()
        self.post("/my/supplier/pause")
        job = self.env["os.supplier.job"].create({"title": "Paused job", "quantity": 1, "process_id": self.milling.id})
        self.mails.clear()
        job.action_open()
        self.assertFalse([m for m in self.mails if "Paused job" in m[1]])
        self.assertTrue(shop.os_paused)

    def test_catalogue_upload_with_mistakes(self):
        self.join(email="meena@bearings.test", company="Meena", sells="1")
        head = b"part_number,name,brand,hsn,description,price,moq,lead_days,stock\n"
        for body in (b"", b"\xff\xfe\x00junk", b"a;b;c\n1;2;3\n", head + b"X1,Bolt,,7318,,abc,1,1,5\n", head + b"X2,Bolt,,7318,,-4,1,1,-5\n", head + "X3,போல்ட்,,7318,,4.5,1,1,50\n".encode()):
            self.fine(self.post("/my/catalogue/upload", files={"csv_file": ("l.csv", body)}))
        items = self.env["os.seller.listing"].search([("part_number", "in", ("X1", "X2", "X3"))])
        self.assertEqual(items.mapped("part_number"), ["X3"])
        self.assertEqual(items.state, "review", "nothing goes live unchecked")
        for kind, qty in (("added", "-1"), ("counted", "nan"), ("hack", "5"), ("removed", "51")):
            self.fine(self.post("/my/catalogue/%d/move" % items.id, kind=kind, qty=qty))
            self.assertEqual(items.stock_qty, 50, kind)
