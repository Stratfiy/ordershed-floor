from datetime import date, timedelta

from freezegun import freeze_time

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged("post_install", "-at_install")
class TestPayouts(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.journal = cls.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", cls.company.id)], limit=1) \
            or cls.env["account.journal"].create({"name": "Bank", "type": "bank", "code": "TBNK"})
        cls.expense = cls.env["account.account"].search([("account_type", "=", "expense")], limit=1)
        cls.pan = cls.env["l10n_in.pan.entity"].create({"name": "AAPFU0939F", "msme_type": "micro"})
        cls.shop = cls.env["res.partner"].create({
            "name": "Shop A, Hosur", "is_company": True, "l10n_in_pan_entity_id": cls.pan.id,
            "email": "accounts@shop-a.example", "os_written_terms": True,
            "bank_ids": [Command.create({"account_number": "123456789012", "bank_bic": "sbin0001234"})],
        })
        cls.distributor = cls.env["res.partner"].create({
            "name": "Distributor, Chennai", "is_company": True, "email": "ar@dist.example",
            "bank_ids": [Command.create({"account_number": "998877665544", "bank_bic": "HDFC0000123"})],
        })
        cls.product = cls.env["product.product"].create({"name": "Motor housing", "type": "consu", "is_storable": True})
        cls.maker = new_test_user(cls.env, "maker", groups="account.group_account_manager")
        cls.checker = new_test_user(cls.env, "checker", groups="account.group_account_manager")

    def _po_and_bill(self, partner, received, billed, price=330.0):
        po = self.env["purchase.order"].create({
            "partner_id": partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_qty": 60, "price_unit": price})],
        })
        po.button_confirm()
        picking = po.picking_ids
        picking.move_ids.quantity = received
        picking.move_ids.picked = True
        picking.with_context(skip_backorder=True, cancel_backorder=True).button_validate()
        bill = self.env["account.move"].create({
            "move_type": "in_invoice", "partner_id": partner.id, "invoice_date": fields.Date.today(), "ref": "INV-0417",
            "invoice_line_ids": [Command.create({"product_id": self.product.id, "quantity": billed, "price_unit": price,
                                                 "purchase_line_id": po.order_line.id, "tax_ids": False})],
        })
        bill.action_post()
        return bill

    def test_msme_deadline(self):
        bill = self._po_and_bill(self.shop, 60, 60)
        self.assertEqual(bill.os_msme_type, "micro")
        self.assertTrue(bill.os_accepted_date)
        # our promise (30 days) is sooner than the legal 45 with signed terms
        self.assertEqual(bill.os_pay_by, bill.os_accepted_date + timedelta(days=30))
        self.company.os_payout_days = 60
        self.assertEqual(bill.os_pay_by, bill.os_accepted_date + timedelta(days=45), "never past the legal limit")
        self.shop.os_written_terms = False
        self.assertEqual(bill.os_pay_by, bill.os_accepted_date + timedelta(days=15))

    def test_our_promise_for_non_msme(self):
        bill = self._po_and_bill(self.distributor, 60, 60)
        self.assertEqual(bill.os_pay_by, bill.os_accepted_date + timedelta(days=30))

    def test_match_and_2b_holds(self):
        short = self._po_and_bill(self.shop, 58, 60)
        self.assertFalse(short.os_match_ok)
        self.assertEqual(short.os_payout_state, "hold_match")
        msme_ok = self._po_and_bill(self.shop, 60, 60)
        self.assertEqual(msme_ok.os_payout_state, "ready", "MSME shops are paid on time even before 2B")
        dist = self._po_and_bill(self.distributor, 60, 60)
        self.assertEqual(dist.os_payout_state, "hold_2b")

    def test_batch_fill_approve_file_pay(self):
        ready = self._po_and_bill(self.shop, 60, 60)
        held = self._po_and_bill(self.shop, 58, 60)
        batch = self.env["os.payout.batch"].with_user(self.maker).create({
            "journal_id": self.journal.id, "date": ready.os_pay_by - timedelta(days=3)})
        batch.action_fill()
        self.assertEqual(batch.line_ids.move_id, ready)
        self.assertNotIn(held, batch.line_ids.move_id)
        with self.assertRaises(UserError):
            batch.with_user(self.maker).action_approve()  # four eyes
        batch.with_user(self.checker).action_approve()
        rows = batch._bank_file_rows()
        self.assertEqual(rows[1][1:4], ["123456789012", "SBIN0001234", "19800.00"])
        batch.line_ids.utr = "SBIN526012345678"
        batch.action_mark_paid()
        self.assertEqual(batch.state, "paid")
        self.assertIn(ready.payment_state, ("paid", "in_payment"))
        advice = self.env["mail.mail"].search([("subject", "like", "Payment sent")], limit=1)
        self.assertIn("SBIN526012345678", advice.body_html)

    def test_buyer_reminders(self):
        buyer = self.env["res.partner"].create({"name": "Deccan Motion Systems", "email": "accounts@deccan.example"})
        inv = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": buyer.id, "invoice_date": date(2027, 1, 1),
            "invoice_date_due": date(2027, 1, 31), "ref": "PO 4500-131",
            "invoice_line_ids": [Command.create({"name": "Bearings", "quantity": 1, "price_unit": 1000, "tax_ids": False})],
        })
        inv.action_post()
        Mail = self.env["mail.mail"]
        for day, step in ((date(2027, 1, 24), "-7"), (date(2027, 1, 25), None), (date(2027, 1, 31), "0"), (date(2027, 2, 7), "7")):
            before = Mail.search_count([("subject", "like", inv.name)])
            with freeze_time(day):
                self.env["account.move"]._cron_os_payment_reminders()
            after = Mail.search_count([("subject", "like", inv.name)])
            self.assertEqual(after - before, 1 if step else 0, day)
        self.assertEqual(inv.os_reminders_sent, "-7,0,7")
        with freeze_time(date(2027, 2, 7)):  # never twice
            self.env["account.move"]._cron_os_payment_reminders()
        self.assertEqual(Mail.search_count([("subject", "like", inv.name)]), 3)
