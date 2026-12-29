# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json

from odoo import Command, fields
from odoo.tests import new_test_user, tagged

from odoo.addons.floor_akbar.tests.common import AkbarCase, looks, says

BUYER = "purchase.group_purchase_user,stock.group_stock_user,account.group_account_invoice,base.group_partner_manager,product.group_product_manager"


@tagged("post_install", "-at_install")
class TestBuying(AkbarCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "tier.definition" in cls.env:  # a company's own approval rules would stop the orders these tests confirm
            cls.env["tier.definition"].search([]).active = False
        cls.buyer = new_test_user(cls.env, "akbar_buyer", groups=BUYER, email="buyer@factory.test")
        cls.tax = cls.env["account.tax"].create({"name": "18% test", "amount": 18, "type_tax_use": "purchase"})
        Product = cls.env["product.product"].with_context(default_supplier_taxes_id=[Command.set(cls.tax.ids)])
        cls.rod = Product.create({"name": "Zed rod 25 mm", "default_code": "ZR25", "type": "consu", "is_storable": True, "supplier_taxes_id": [Command.set(cls.tax.ids)]})
        cls.wire = Product.create({"name": "Zed wire", "type": "consu", "is_storable": True, "supplier_taxes_id": [Command.set(cls.tax.ids)]})
        cls.a, cls.b = cls.env["res.partner"].create([
            {"name": "Alpha Zed Metals", "is_company": True, "supplier_rank": 1, "email": "sales@alpha.test"},
            {"name": "Beta Zed Metals", "is_company": True, "supplier_rank": 1, "email": "sales@beta.test"}])
        cls.today = fields.Date.to_string(fields.Date.today())

    def staff(self, login="akbar_buyer"):
        self.authenticate(login, login)
        return self.chat("/akbar/v1", page="/odoo")

    def refused(self, talk, form, **values):
        res = talk(op="form", form=form, values=values)
        self.assertFalse(res["ok"], res)
        return res["error"]

    def rfq(self, talk, items="10 x ZR25", vendors="Alpha Zed Metals", send="no"):
        before = self.env["purchase.order"].search([])
        self.confirm(talk, "rfq", items=items, vendors=vendors, send=send)
        return self.env["purchase.order"].search([]) - before

    def ordered(self, talk, price="100", **kw):
        po = self.rfq(talk, **kw)
        self.confirm(talk, "prices", order=str(po.id), prices=price)
        self.confirm(talk, "order", order=str(po.id), send="no")
        self.assertEqual(po.state, "purchase")
        return po

    def test_request_to_paid(self):
        """The whole purchase, done from the chat, one Confirm at a time."""
        new_test_user(self.env, "akbar_operator", groups="base.group_user")
        ask = self.staff("akbar_operator")
        self.assertIn("with the buyers", self.text(self.confirm(ask, "need", items="10 x ZR25\n4 nos Zed bracket special", reason="Line 2")))
        need = self.env["floor.need"].search([], limit=1)
        self.assertEqual((need.state, need.user_id.login, need.line_ids[1].name, need.line_ids[1].product_id.id), ("asked", "akbar_operator", "Zed bracket special", False))
        self.assertFalse(ask(op="form", form="rfq")["ok"])  # not a buyer

        talk = self.staff()
        self.assertIn(need.name, json.dumps(talk(op="do", do="buying")))
        res = talk(op="form", form="rfq", values={"need": str(need.id), "vendors": "Alpha Zed Metals, sales@beta.test", "send": "yes"})
        shown = json.dumps(self.card(res, "confirm"))
        self.assertIn("sales@alpha.test", shown)
        self.assertIn("new item, will be added", shown)
        self.assertFalse(need.purchase_ids)  # nothing before Confirm
        talk(op="confirm", action=self.card(res, "confirm")["action"], yes=True)
        one, two = need.purchase_ids.sorted("id")
        self.assertEqual((one.state, two.state, need.state), ("sent", "sent", "quotes"))
        self.assertEqual(len(self.env["mail.mail"].search([("model", "=", "purchase.order"), ("res_id", "in", (one | two).ids)]) or
                             self.env["mail.message"].search([("model", "=", "purchase.order"), ("res_id", "in", (one | two).ids), ("message_type", "=", "email_outgoing")])) >= 2, True)
        self.assertFalse(any(one.order_line.mapped("price_unit")))

        # prices, then the comparison is plain arithmetic
        self.assertIn("2 items", self.refused(talk, "prices", order=str(one.id), prices="100"))
        self.confirm(talk, "prices", order=str(one.id), prices="ZR25 @ 100\nZed bracket special = Rs 50", arrives="2027-01-20", quote_no="Q-7")
        self.assertEqual((one.amount_untaxed, one.partner_ref, str(one.date_planned.date())), (1200, "Q-7", "2027-01-20"))
        self.confirm(talk, "prices", order=str(two.id), prices="Zed rod: 90\nZed bracket: 45")
        res = talk(op="do", do="compare:%d" % need.id)
        self.assertEqual(self.card(res, "list")["rows"][0][0], "Beta Zed Metals (lowest)")

        # order from one, cancel the other
        self.confirm(talk, "order", order=str(two.id), others="cancel", send="yes")
        self.assertEqual((two.state, one.state, need.state), ("purchase", "cancel", "ordered"))

        # goods arrive in two lots
        self.assertIn("only 10", self.refused(talk, "receive", order=str(two.id), what="12 x ZR25"))
        self.confirm(talk, "receive", order=str(two.id), what="6 x ZR25", paper="DC-1")
        self.assertEqual((two.order_line[0].qty_received, two.receipt_status), (6, "partial"))

        # a bill for everything does not match what came
        rod, bracket = two.order_line
        self.confirm(talk, "receive", order=str(two.id), what="all")
        self.assertEqual((rod.qty_received, bracket.qty_received, two.receipt_status), (10, 4, "full"))
        due = two._floor_to_bill()
        self.confirm(talk, "bill", order=str(two.id), bill_no="INV/12", bill_date=self.today, total=str(due))
        bill = two.invoice_ids
        self.assertEqual((bill.state, bill.ref, bill.amount_total), ("draft", "INV/12", due))
        self.assertFalse(bill._floor_match()[1])
        self.confirm(talk, "post_bill", bill=str(bill.id))
        self.assertEqual(bill.state, "posted")
        self.assertEqual(two.floor_buy_path()["key"], "matched")

        # paid in two parts
        bank = self.env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", self.env.company.id)], limit=1)
        self.assertIn("left to pay", self.refused(talk, "paid", bill=str(bill.id), amount=str(due + 5), on=self.today, **{"from": str(bank.id)}))
        self.confirm(talk, "paid", bill=str(bill.id), amount="100", on=self.today, **{"from": str(bank.id)})
        self.assertEqual(bill.payment_state, "partial")
        res = self.confirm(talk, "paid", bill=str(bill.id), amount=str(due - 100), on=self.today, utr="UTR1", **{"from": str(bank.id)})
        path = two.floor_buy_path()
        self.assertEqual((path["key"], path["next"], {s["state"] for s in path["steps"]}), ("paid", "Nothing: it is complete", {"done"}))
        self.assertIn("complete", self.text(res))

    def test_bill_that_does_not_match(self):
        talk = self.staff()
        po = self.ordered(talk)
        self.assertNotIn(str(po.id), [c[0] for c in self.env["akbar.brain"].with_user(self.buyer)._forms_for_buying().get("bill", {"fields": [(0, 0, [])]})["fields"][0][2]])
        self.confirm(talk, "receive", order=str(po.id), what="all")
        res = talk(op="form", form="bill", values={"order": po.name, "bill_no": "INV-9", "bill_date": self.today, "total": "1500"})
        self.assertIn("differ", json.dumps(self.card(res, "confirm")))
        talk(op="confirm", action=self.card(res, "confirm")["action"], yes=True)
        bill = po.invoice_ids
        self.assertEqual(bill.state, "draft")
        self.assertTrue(bill.activity_ids)
        self.assertIn("1500", self.refused(talk, "post_bill", bill=str(bill.id)))
        bill.floor_paper_total = bill.amount_total
        bill.invoice_line_ids.quantity = 12  # someone changes the draft: more than received
        bill.floor_paper_total = bill.amount_total
        self.assertIn("received 10", self.refused(talk, "post_bill", bill=str(bill.id)))

    def test_same_bill_twice(self):
        talk = self.staff()
        po = self.ordered(talk)
        self.confirm(talk, "receive", order=str(po.id), what="4 x ZR25")
        self.confirm(talk, "bill", order=str(po.id), bill_no="INV-0012/26", bill_date=self.today, total="472")
        self.confirm(talk, "receive", order=str(po.id), what="all")
        self.assertIn("already in Floor", self.refused(talk, "bill", order=str(po.id), bill_no="inv 0012 26", bill_date=self.today, total="708"))

    def test_lot_number(self):
        steel = self.rod.copy({"name": "Zed traced steel", "default_code": "ZTS", "tracking": "lot"})
        talk = self.staff()
        po = self.ordered(talk, items="8 x ZTS")
        self.assertIn("heat number", self.refused(talk, "receive", order=str(po.id), what="all"))
        self.confirm(talk, "receive", order=str(po.id), what="5 x ZTS", lot="H-771")
        self.assertEqual((po.order_line.qty_received, self.env["stock.lot"].search([("product_id", "=", steel.id)]).name), (5, "H-771"))
        self.assertEqual(sum(po.picking_ids.filtered(lambda p: p.state != "done").move_ids.mapped("product_uom_qty")), 3)

    def test_changed_after_it_was_shown(self):
        talk = self.staff()
        po = self.rfq(talk)
        self.confirm(talk, "prices", order=str(po.id), prices="100")
        card = self.card(talk(op="form", form="order", values={"order": str(po.id), "send": "no"}), "confirm")
        po.order_line.price_unit = 999
        self.assertIn("changed since", self.text(talk(op="confirm", action=card["action"], yes=True)))
        self.assertEqual(po.state, "draft")

    def test_a_missing_date_is_not_a_promise(self):
        talk = self.staff()
        po = self.ordered(talk)
        self.assertFalse(po._floor_due())
        self.assertNotIn("late", po.floor_buy_path()["next"])
        po.write({"floor_no_date": False, "date_planned": "2026-01-05 12:00:00"})
        self.assertIn("(late)", po.floor_buy_path()["next"])

    def test_no_order_without_a_price(self):
        talk = self.staff()
        po = self.rfq(talk)
        self.assertIn("price first", self.refused(talk, "order", order=str(po.id), send="no"))

    def test_names_are_never_guessed(self):
        talk = self.staff()
        self.assertIn("Which vendor", self.refused(talk, "rfq", items="1 x ZR25", vendors="Zed Metals", send="no"))
        self.assertIn("Which one is Zed", self.refused(talk, "rfq", items="1 x Zed", vendors="Alpha Zed Metals", send="no"))
        self.assertIn("not in Floor yet", self.refused(talk, "rfq", items="1 x ZR25", vendors="Nobody Ltd", send="no"))
        self.assertIn("counted in", self.refused(talk, "rfq", items="5 kg Zed wire", vendors="Alpha Zed Metals", send="no"))
        self.assertIn("listed twice", self.refused(talk, "rfq", items="1 x ZR25\n2 x Zed rod 25 mm", vendors="Alpha Zed Metals", send="no"))
        self.assertIn("quantity first", self.refused(talk, "rfq", items="some rods", vendors="Alpha Zed Metals", send="no"))
        self.a.email = False
        self.assertIn("No email address", self.refused(talk, "rfq", items="1 x ZR25", vendors="Alpha Zed Metals", send="yes"))

    def test_reading_items(self):
        read = self.env["akbar.brain"]._items
        self.assertEqual([(i["qty"], i["product_id"], i["price"]) for i in read("- 1,250 x ZR25 @ ₹12.50\n2 pcs Zed wire")], [(1250, self.rod.id, 12.5), (2, self.wire.id, None)])
        new = read("3.5 kg Zed unknown stuff 40x40")[0]
        self.assertEqual((new["qty"], new["name"], self.env["uom.uom"].browse(new["uom_id"]).name), (3.5, "Zed unknown stuff 40x40", "kg"))
        self.assertEqual(read("4 M8 bolt zed")[0]["name"], "M8 bolt zed")

    def test_cancel_chase_and_add_vendor(self):
        talk = self.staff()
        po = self.ordered(talk)
        self.confirm(talk, "chase", order=str(po.id), message="Where is it? <b>")
        mail = self.env["mail.mail"].search([("email_to", "=", "sales@alpha.test")], limit=1)
        self.assertIn("&lt;b&gt;", mail.body_html)
        self.confirm(talk, "cancel_order", order=str(po.id), reason="Not needed")
        self.assertEqual(po.state, "cancel")
        self.confirm(talk, "vendor", name="Gamma Zed", email="g@gamma.test")
        self.assertTrue(self.env["res.partner"].search([("name", "=", "Gamma Zed"), ("supplier_rank", ">", 0)]))
        self.assertIn("already in Floor", self.refused(talk, "vendor", name="gamma zed"))

    def test_approval_rule(self):
        if "tier.definition" not in self.env:
            self.skipTest("Approvals is not installed")
        boss = new_test_user(self.env, "akbar_boss2", groups="purchase.group_purchase_manager")
        self.env["tier.definition"].create({"name": "Big orders", "model_id": self.env.ref("purchase.model_purchase_order").id, "review_type": "individual",
                                            "reviewer_id": boss.id, "definition_domain": "[('amount_total', '>', 500)]"})
        talk = self.staff()
        po = self.rfq(talk)
        self.confirm(talk, "prices", order=str(po.id), prices="100")
        res = talk(op="form", form="order", values={"order": str(po.id), "send": "yes"})
        self.assertIn("Needed first", json.dumps(self.card(res, "confirm")))
        self.assertIn("sent for approval", self.text(talk(op="confirm", action=self.card(res, "confirm")["action"], yes=True)))
        self.assertEqual(po.state, "draft")
        self.assertFalse(talk(op="form", form="approve", values={"order": str(po.id), "answer": "approve"})["ok"])  # not the approver
        chief = self.staff("akbar_boss2")
        self.assertIn("say why", self.refused(chief, "approve", order=str(po.id), answer="reject"))
        self.confirm(chief, "approve", order=str(po.id), answer="approve", comment="Fine")
        self.assertEqual(po.validation_status, "validated")
        self.confirm(self.staff(), "order", order=str(po.id), send="no")
        self.assertEqual(po.state, "purchase")

    def test_two_step_rule(self):
        self.env.company.write({"po_double_validation": "two_step", "po_double_validation_amount": 100})
        talk = self.staff()
        po = self.rfq(talk)
        self.confirm(talk, "prices", order=str(po.id), prices="100")
        self.confirm(talk, "order", order=str(po.id), send="no")
        self.assertEqual((po.state, po.floor_buy_path()["next"]), ("to approve", "An approver must answer"))

    def test_ai_fills_the_bill_from_a_photo(self):
        talk = self.staff()
        po = self.ordered(talk)
        self.confirm(talk, "receive", order=str(po.id), what="all")
        sent = self.script(
            looks("read_purchase_paper"),
            says(json.dumps({"kind": "bill", "vendor": "Alpha Zed Metals", "number": "A-5", "date": self.today, "order_number": po.name, "total_with_tax": 1180})),
            looks("prepare_form", form="bill", values={"order": po.name, "bill_no": "A-5", "bill_date": self.today, "total": "1180"}),
            says("Please check the bill against the paper."))
        res = talk(op="say", text="enter this", files=[{"name": "bill.jpg", "data": base64.b64encode(b"\xff\xd8x").decode()}])
        card = self.card(res, "confirm")
        self.assertIn("They agree", json.dumps(card))
        self.assertIn(po.name, json.dumps(sent[2]["messages"]))
        self.assertFalse(po.invoice_ids)
        talk(op="confirm", action=card["action"], yes=True)
        self.assertEqual(self.env["ir.attachment"].search([("res_model", "=", "account.move"), ("res_id", "=", po.invoice_ids.id)]).mapped("name"), ["bill.jpg"])

    def test_ai_sees_the_open_page_and_order(self):
        talk = self.staff()
        po = self.ordered(talk)
        sent = self.script(looks("purchase_path", order=po.name), says("It waits for the goods."))
        res = talk(op="say", text="what about this one?", page="/odoo/purchase.order/%d" % po.id)
        self.assertIn(po.name, sent[0]["system"])
        self.assertTrue(self.card(res, "steps"))
        self.assertIn({"label": "Receive goods", "form": "receive", "values": {"order": str(po.id)}}, self.card(res, "buttons")["items"])

    def test_people_without_rights(self):
        new_test_user(self.env, "akbar_plain2", groups="base.group_user")
        talk = self.staff("akbar_plain2")
        forms = self.env["akbar.brain"].with_user(talk.record.user_id)._forms(talk.record.with_user(talk.record.user_id).sudo())
        self.assertFalse({"rfq", "order", "approve", "receive", "bill", "post_bill", "paid", "vendor", "new_quote"} & set(forms))
        self.assertIn("need", forms)

    def test_low_stock_and_item(self):
        self.env["stock.warehouse.orderpoint"].create({"product_id": self.rod.id, "product_min_qty": 5, "product_max_qty": 20})
        talk = self.staff()
        self.ordered(talk, price="77", items="1 x Zed wire")
        self.script(looks("low_stock"), says("One item is low."), looks("item_buying", item="Zed wire"), says("You last paid 77 INR."))
        res = talk(op="say", text="what is low?")
        self.assertIn("20 x [ZR25] Zed rod 25 mm", json.dumps(self.card(res, "buttons")))
        self.assertIn("77", self.text(talk(op="say", text="what did we pay for wire?")))

    def test_monthly_ai_limit(self):
        self.script(says("one"))
        self.icp.set_str("floor_akbar.ai_tokens_per_month", "1")
        talk = self.staff()
        self.env["akbar.message"].sudo().create({"chat_id": talk.record.id, "author": "akbar", "body": "x", "tokens": 5})
        talk(op="say", text="hello")
        self.assertIn("busy", talk.record.message_ids[-1].error)

    def test_enquiry_and_quotation(self):
        if "sale.order" not in self.env or "crm.lead" not in self.env:
            self.skipTest("Sales is not installed")
        new_test_user(self.env, "akbar_seller", groups="sales_team.group_sale_salesman")
        talk = self.staff("akbar_seller")
        self.confirm(talk, "new_enquiry", company="Zed Buyer", need="100 brackets")
        self.assertEqual(self.env["crm.lead"].search([("partner_name", "=", "Zed Buyer")]).user_id.login, "akbar_seller")
        self.rod.sale_ok = True
        res = self.confirm(talk, "new_quote", customer="Alpha Zed Metals", items="3 x ZR25 @ 200")
        order = self.env["sale.order"].search([("partner_id", "=", self.a.id)])
        self.assertEqual((order.state, order.amount_untaxed), ("draft", 600), res)
