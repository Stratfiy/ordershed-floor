# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import timedelta
from unittest.mock import patch

import requests

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestDeals(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "tier.definition" in cls.env:  # a company's own approval rules are tested on their own below
            cls.env["tier.definition"].search([]).active = False
        cls.company = cls.env.company
        inr = cls.env.ref("base.INR")
        if cls.company.currency_id != inr:  # a blank database starts in dollars, and only rupee payments are automatic
            inr.active = True
            cls.company.currency_id = inr
        cls.company.write({"os_prepaid": True, "os_auto_limit": 200000, "os_auto_day": 1000000, "os_offers_min": 0})
        cls.env.user.group_ids |= cls.env.ref("account.group_account_manager") | cls.env.ref("account.group_validate_bank_account")
        if not cls.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1):
            cls.env["account.journal"].create({"name": "Bank", "type": "bank", "code": "TBNK"})
        cls.gst = cls.env["account.tax"].create({"name": "GST test 18", "amount": 18, "type_tax_use": "sale", "company_id": cls.company.id})
        cls.part = cls.env.ref("ordershed_supplier.product_made_to_drawing")
        cls.part.taxes_id = cls.gst
        Partner = cls.env["res.partner"]
        cls.vega, other = Partner.create([{"name": n, "is_company": True, "customer_rank": 1} for n in ("Vega Drones", "Other Buyer")])
        cls.asha, olga = [new_test_user(cls.env, login, groups="base.group_portal", password="portal-pass-1", email=login) for login in ("asha@vega.test", "o@other.test")]
        cls.asha.partner_id.parent_id, olga.partner_id.parent_id = cls.vega, other
        cls.shops = Partner.create([{"name": "Secret Shop %d" % n, "is_company": True, "email": "s%d@shop.test" % n, "os_supplier_type": "manufacturer", "os_trust": "verified",
                                     "country_id": cls.env.ref("base.in").id,
                                     "bank_ids": [Command.create({"account_number": "12345678901%d" % n, "bank_bic": "SBIN0001234"})]} for n in range(3)])

    def setup_job(self, prices=((100, 20), (110, 10), (90, 40)), needed=25):
        so = self.env["sale.order"].create({"partner_id": self.asha.partner_id.id, "os_from_portal": True, "os_requirement": "Motor mount"})
        job = self.env["os.supplier.job"].create({"title": "Motor mount", "quantity": 100, "sale_id": so.id, "markup_percent": 20, "state": "open",
                                                  "needed_by": fields.Date.today() + timedelta(days=needed)})
        self.env["os.supplier.quote"].create([{"job_id": job.id, "supplier_id": s.id, "unit_price": p, "lead_days": d} for s, (p, d) in zip(self.shops, prices)])
        return so, job

    def placed(self, **kw):
        """An order the buyer chose and paid, with the shop's order confirmed."""
        so, job = self.setup_job(**kw)
        job.action_os_show()
        so._os_choose({job.id: job._os_offers()[0]["quote"].id})
        so.order_line.tax_ids = False
        so.action_os_money_received()
        po = job.purchase_id
        po.order_line.tax_ids = False
        return so, job, po

    def step(self, po, kind):
        return po.os_step_ids.filtered(lambda s: s.kind == kind)

    def trust(self, po):
        po.partner_id.bank_ids.allow_out_payment = True

    def receive_and_bill(self, po):
        picking = po.picking_ids
        for move in picking.move_ids:
            move.quantity, move.picked = move.product_uom_qty, True
        picking.button_validate()
        bill = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": po.partner_id.id, "invoice_date": fields.Date.today(), "ref": "INV-1", "invoice_line_ids": [
            Command.create({"product_id": l.product_id.id, "quantity": l.product_qty, "price_unit": l.price_unit, "purchase_line_id": l.id, "tax_ids": False}) for l in po.order_line]})
        bill.action_post()
        return bill

    def inspect(self, po, result="pass"):
        return self.env["os.inspection"].create({"purchase_id": po.id, "line_ids": [Command.create({"characteristic": "Bore", "result": result})]})

    # ------------------------------------------------------------ offers
    def test_offers(self):
        so, job = self.setup_job()
        self.authenticate("asha@vega.test", "portal-pass-1")
        self.assertNotIn(so.name, self.url_open("/my/offers").text)
        job.action_os_show()
        rows = job._os_offers()
        self.assertEqual([r["days"] for r in rows][-1], 40, "the cheapest is late, so it comes last")
        self.assertTrue(rows[0]["best"] and rows[0]["in_time"])
        self.assertIn("ready by your date", rows[0]["why"].lower())
        page = self.url_open("/my/offers/%d" % so.id).text
        self.assertIn("Best fit", page)
        self.assertIn("no delivery record yet", page)
        self.assertNotIn("Secret Shop", page)
        self.assertNotIn("100.00\xa0each", page, "the shop's own price is not shown")

        foreign = self.setup_job()[1].quote_ids[0]
        res = self.url_open("/my/offers/%d" % so.id, data={"job_%d" % job.id: foreign.id, "csrf_token": self.csrf_token()})
        self.assertIn("Please choose an offer", res.text)
        pick = rows[1]["quote"]
        res = self.url_open("/my/offers/%d" % so.id, data={"job_%d" % job.id: pick.id, "csrf_token": self.csrf_token()})
        self.assertIn("/my/orders/%d" % so.id, res.url)
        self.assertEqual((so.state, so.order_line.price_unit, so.order_line.product_uom_qty), ("sent", pick.buyer_unit_price, 100))
        self.assertTrue(so._has_to_be_paid())
        self.assertNotIn("Secret Shop", res.text)

        self.authenticate("o@other.test", "portal-pass-1")
        self.assertNotIn("Motor mount", self.url_open("/my/offers/%d" % so.id).text)

    def test_gst_is_in_the_total(self):
        so, job = self.setup_job()
        job.action_os_show()
        quote = job.quote_ids[0]
        so._os_choose({job.id: quote.id})
        self.assertEqual(so.order_line.tax_ids, self.gst)
        self.assertAlmostEqual(so.amount_total, quote.buyer_total * 1.18, 2)

    def test_no_offers_without_a_gst_rate(self):
        self.company.os_offers_min = 3
        empty = self.env["account.tax"].create({"name": "Empty", "amount": 0, "type_tax_use": "sale", "company_id": self.company.id})
        for tax in (self.env["account.tax"], empty):
            self.part.taxes_id = tax
            _so, job = self.setup_job()
            self.assertFalse(job.os_shown)
            with self.assertRaises(UserError):
                job.action_os_show()

    def test_offers_by_themselves(self):
        self.company.os_offers_min = 3
        self.assertTrue(self.setup_job()[1].os_shown)
        self.assertFalse(self.setup_job(prices=((100, 20),))[1].os_shown)

    def test_record_counts(self):
        shop = self.shops[0]
        self.assertFalse(shop._os_record()["known"])
        for n in range(3):
            po = self.env["purchase.order"].create({"partner_id": shop.id, "order_line": [Command.create({
                "product_id": self.env.ref("ordershed_supplier.product_made_to_drawing").id, "product_qty": 1, "price_unit": 5,
                "date_planned": fields.Datetime.now() + timedelta(days=3 if n else -3)})]})
            po.button_confirm()
            po.picking_ids.move_ids.write({"quantity": 1, "picked": True})
            po.picking_ids.button_validate()
            self.inspect(po)
        record = shop._os_record()
        self.assertEqual((record["known"], record["on_time"], record["passed"]), (True, 67, 100))

    # ------------------------------------------------------------ prepaid
    def test_nothing_starts_before_the_money(self):
        so, job = self.setup_job()
        job.action_os_show()
        so._os_choose({job.id: job.quote_ids[0].id})
        with self.assertRaises(UserError):
            so.action_confirm()
        with self.assertRaises(UserError):
            job.quote_ids[0].action_award()
        so.action_os_money_received()
        self.assertEqual((so.state, job.state, job.purchase_id.state), ("sale", "awarded", "purchase"))
        self.vega.os_terms_approved = True
        self.assertFalse(self.setup_job()[0].os_prepaid, "a buyer with approved terms keeps them")

    def test_our_approval_rule_still_applies(self):
        """The buyer pays, the shop order is made, and it waits for the person who approves purchase orders."""
        if "tier.definition" not in self.env or not hasattr(self.env["purchase.order"], "request_validation"):
            self.skipTest("the approvals app is not installed")
        self.env["tier.definition"].search([]).active = False
        self.env["tier.definition"].create({"name": "Founder", "model_id": self.env["ir.model"]._get_id("purchase.order"), "review_type": "individual",
                                            "reviewer_id": self.env.ref("base.user_admin").id})
        so, job = self.setup_job()
        job.action_os_show()
        so._os_choose({job.id: job.quote_ids[0].id})
        so.action_os_money_received()
        po = job.purchase_id
        self.assertEqual((so.state, job.state, po.state), ("sale", "awarded", "draft"))
        self.assertTrue(po.review_ids, "it is in the approver's list")
        self.assertFalse(po.os_step_ids.filtered(lambda s: s.state in ("ready", "sending", "paid")), "no payout before approval")
        self.assertTrue(so.activity_ids.filtered(lambda a: "Approve and confirm" in (a.summary or "")))

    def test_shop_changed_its_quote(self):
        so, job = self.setup_job()
        job.action_os_show()
        so._os_choose({job.id: job.quote_ids[0].id})
        job.quote_ids[0].unit_price += 50
        so.action_os_money_received()
        self.assertFalse(job.purchase_id)
        self.assertTrue(so.activity_ids.filtered(lambda a: "by hand" in (a.summary or "")))

    # ------------------------------------------------------------ milestones
    def test_milestones_pay_in_order_and_once(self):
        so, job, po = self.placed()
        total = po.amount_total
        self.assertEqual(sum(po.os_step_ids.mapped("percent")), 100)
        self.assertEqual(po.os_advance_state, "none", "the weekly batch does not pay an advance as well")
        Step = self.env["os.payout.step"]
        Step._run()
        self.assertEqual(self.step(po, "advance").state, "hold")
        self.assertIn("by phone", self.step(po, "advance").why)
        self.trust(po)
        Step._run()
        self.assertEqual(po.os_step_ids.mapped("state"), ["ready", "waiting", "waiting"])
        self.assertIn("url", self.step(po, "advance").action_bank_file())
        self.step(po, "advance").action_mark_paid()
        self.assertEqual(self.step(po, "advance").payment_id.amount, total * 0.3)

        self.inspect(po)
        Step._run()
        self.step(po, "inspected").action_mark_paid()
        bill = self.receive_and_bill(po)
        self.assertEqual(bill.os_payout_state, "steps")
        self.assertAlmostEqual(bill.amount_residual, total * 0.3)
        Step._run()
        self.assertEqual((self.step(po, "accepted").state, self.step(po, "accepted").why), ("waiting", "The buyer has not accepted yet"))
        self.env["os.order.update"].create({"sale_id": so.id, "step": "delivered"})
        Step._run()
        last = self.step(po, "accepted")
        self.assertEqual(last.state, "ready")
        last.action_mark_paid()
        self.assertEqual(sum(po.os_step_ids.payment_id.mapped("amount")), total)
        self.assertEqual(bill.amount_residual, 0)
        last.action_mark_paid()
        Step._run()
        self.assertEqual(len(po.os_step_ids.payment_id), 3)

    def test_problems_stop_payouts(self):
        so, _job, po = self.placed()
        self.trust(po)
        report = self.inspect(po, "fail")
        po._os_check_steps()
        self.assertEqual((self.step(po, "advance").state, self.step(po, "inspected").state), ("ready", "hold"))
        report.line_ids.result = "pass"
        po._os_check_steps()
        self.assertEqual(self.step(po, "inspected").state, "ready")
        self.env["os.order.update"].create({"sale_id": so.id, "step": "problem_buyer"})
        po._os_check_steps()
        self.assertEqual(set(po.os_step_ids[:2].mapped("state")), {"hold"}, "a dispute stops everything not sent yet")
        clerk = new_test_user(self.env, "clerk", groups="account.group_account_invoice")
        with self.assertRaises(UserError):
            self.step(po, "inspected").with_user(clerk).action_approve()
        self.step(po, "inspected").action_approve()
        self.assertEqual(self.step(po, "inspected").state, "ready")

    def test_limits(self):
        self.company.os_auto_limit = 100
        _so, _job, po = self.placed()
        self.trust(po)
        po._os_check_steps()
        self.assertIn("limit", self.step(po, "advance").why)
        self.step(po, "advance").action_approve()
        self.assertEqual(self.step(po, "advance").state, "ready")

    def test_day_limit(self):
        self.company.os_auto_day = 4000
        first, second = self.placed()[2], self.placed()[2]
        self.trust(first)
        first._os_check_steps()
        second._os_check_steps()
        self.assertEqual((self.step(first, "advance").state, self.step(second, "advance").state), ("ready", "hold"))

    def test_changed_bank_account(self):
        _so, _job, po = self.placed()
        self.trust(po)
        po._os_check_steps()
        self.assertEqual(self.step(po, "advance").state, "ready")
        po.partner_id.bank_ids.account_number = "999999999999"
        self.assertFalse(po.partner_id.bank_ids.allow_out_payment)
        po._os_check_steps()
        self.assertEqual(self.step(po, "advance").state, "hold")

    # ------------------------------------------------------------ RazorpayX, played from a script
    def razorpay(self, *payouts):
        icp = self.env["ir.config_parameter"].sudo()
        for k in ("key_id", "key_secret", "account"):
            icp.set_str("ordershed_deals.razorpayx_" + k, "test-" + k)
        todo, asked = list(payouts), []

        def _call(step, keys, method, path, body=None, once=None):
            asked.append((method, path, body, once))
            if path == "/contacts":
                return 200, {"id": "cont_1"}
            if path == "/fund_accounts":
                return 200, {"id": "fa_1"}
            answer = todo.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.patch(type(self.env["os.payout.step"]), "_call", _call)
        return asked

    def test_sent_by_itself(self):
        _so, _job, po = self.placed()
        self.trust(po)
        asked = self.razorpay(requests.Timeout(), (200, {"id": "pout_1", "status": "processing"}), (200, {"id": "pout_1", "status": "processed", "utr": "UTR9"}))
        step, Step = self.step(po, "advance"), self.env["os.payout.step"]
        with patch.object(type(Step), "_follow", lambda s, keys: None):  # look at the moment right after the timeout
            Step._run()
        self.assertEqual(step.state, "sending", "after a timeout we do not know, so it is never started afresh")
        with self.assertRaises(UserError):
            step.action_mark_paid()
        Step._run()
        self.assertEqual((step.state, step.provider_ref), ("sending", "pout_1"))
        Step._run()
        self.assertEqual((step.state, step.utr), ("paid", "UTR9"))
        pays = [a for a in asked if a[1] == "/payouts"]
        self.assertEqual(len(pays), 2)
        self.assertEqual({a[3] for a in pays}, {step.key}, "both tries carry the same key")
        self.assertEqual(pays[0][2]["amount"], round(po.amount_total * 30))
        self.assertEqual(len(step.payment_id), 1)

    def test_refused_then_tried_again(self):
        _so, _job, po = self.placed()
        self.trust(po)
        self.razorpay((400, {"error": {"description": "Invalid IFSC"}}), (200, {"id": "pout_2", "status": "processed", "utr": "U2"}))
        step, Step = self.step(po, "advance"), self.env["os.payout.step"]
        Step._run()
        self.assertEqual((step.state, step.why, step.payment_id.id), ("failed", "Invalid IFSC", False))
        old = step.key
        Step._run()
        self.assertEqual(step.state, "failed", "a refused payment waits for a person")
        step.action_retry()
        Step._run()
        self.assertEqual(step.state, "paid")
        self.assertNotEqual(step.key, old)
