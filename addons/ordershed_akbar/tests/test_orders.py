# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json
from datetime import timedelta

from odoo import Command, fields
from odoo.tests import new_test_user, tagged

from odoo.addons.floor_akbar.tests.common import AkbarCase, looks, says


@tagged("post_install", "-at_install")
class TestOrders(AkbarCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "tier.definition" in cls.env:  # a company's own approval rules would stop the orders these tests confirm
            cls.env["tier.definition"].search([]).active = False
        Partner = cls.env["res.partner"]
        cls.buyer = Partner.create({"name": "Vega Drones Pvt Ltd", "is_company": True, "customer_rank": 1, "country_id": cls.env.ref("base.in").id})
        cls.asha = Partner.create({"name": "Asha Rao", "parent_id": cls.buyer.id, "email": "asha@vega.test", "customer_rank": 1})
        cls.shop = Partner.create({"name": "Secret Shop Works", "is_company": True, "email": "owner@shop.test", "supplier_rank": 1,
                                   "os_supplier_type": "manufacturer", "os_trust": "verified", "country_id": cls.env.ref("base.in").id})
        cls.part = cls.env["product.product"].create({"name": "Motor mount", "type": "consu", "is_storable": True, "list_price": 850, "invoice_policy": "delivery"})

    def as_buyer(self):
        talk = self.chat()
        self.assertTrue(self.check_email(talk, "asha@vega.test")["ok"])
        return talk

    def as_shop(self):
        talk = self.chat("/site/v1/akbar", page="/sell/")
        self.assertTrue(self.check_email(talk, "owner@shop.test")["ok"])
        return talk

    def order(self, qty=100, **vals):
        return self.env["sale.order"].create(dict({"partner_id": self.asha.id, "client_order_ref": "PO-77", "order_line": [
            Command.create({"product_id": self.part.id, "product_uom_qty": qty})]}, **vals))

    def receive(self, picking):
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, "done")

    def test_enquiry_to_closed(self):
        """The whole life of one order, driven by the chat and by the team in Floor."""
        # 1. the buyer sends a requirement with a drawing
        buyer = self.as_buyer()
        self.assertIn("Fill in", self.text(buyer(op="form", form="enquiry")))
        buyer(op="say", text="drawing here", files=[{"name": "mount.pdf", "data": base64.b64encode(b"%PDF-1.4").decode()}])
        out = self.text(self.confirm(buyer, "enquiry", need="Motor mount for a drone", quantity="100", material="Al 6061", needed_by="2027-02-15", nda="yes"))
        so = self.env["sale.order"].search([("partner_id", "=", self.asha.id)])
        self.assertIn(so.name, out)
        self.assertEqual(so.os_path()["key"], "received")
        self.assertIn("NDA", so.os_requirement)
        self.assertEqual(self.env["ir.attachment"].search([("res_model", "=", "sale.order"), ("res_id", "=", so.id)]).mapped("name"), ["mount.pdf"])
        self.assertTrue(so.activity_ids.filtered(lambda a: a.summary == "Quote this requirement"))

        # 2-3. the team prices it and sends the quote
        so.order_line = [Command.create({"product_id": self.part.id, "product_uom_qty": 100, "price_unit": 1000, "tax_ids": [Command.clear()]})]
        self.assertEqual(so.os_path()["key"], "pricing")
        self.assertIn("not priced yet", json.dumps(so.os_buyer_view()))
        so.action_quotation_sent()
        self.assertEqual(so.os_path()["key"], "quoted")
        self.assertIn("ready to approve", json.dumps(self.chat_again(buyer)))

        # a job goes to the shops; the shop sends its price in the chat
        job = self.env["os.supplier.job"].create({"title": "Motor mount", "quantity": 100, "material": "Al 6061", "sale_id": so.id, "state": "open"})
        shop = self.as_shop()
        res = shop(op="do", do="jobs")
        self.assertIn(job.name, json.dumps(res))
        self.assertNotIn("Vega", json.dumps(res))
        self.assertIn("with our team", self.text(self.confirm(shop, "supplier_quote", job=str(job.id), unit_price="640.50", lead_days="12")))
        self.assertEqual((job.quote_ids.unit_price, job.quote_ids.lead_days), (640.5, 12))
        self.confirm(shop, "supplier_quote", job=str(job.id), unit_price="12345.67", lead_days="12")
        self.assertEqual((len(job.quote_ids), job.quote_ids.unit_price), (1, 12345.67))
        self.confirm(shop, "supplier_quote", job=str(job.id), unit_price="640", lead_days="12")
        self.confirm(shop, "supplier_question", job=str(job.id), question="Is anodising needed?")
        self.assertEqual(job.query_ids.question, "Is anodising needed?")

        # 4-5. the buyer accepts, the team awards the job
        so.action_confirm()
        self.assertEqual(so.os_path()["key"], "confirmed")
        job.quote_ids.action_award()
        po = job.purchase_id
        self.assertEqual(so.os_path()["key"], "confirmed")  # not placed until the shop order is confirmed
        po.button_confirm()
        self.assertEqual(so.os_path()["key"], "placed")

        # 6-7. the shop reports from its chat
        self.assertIn("status", json.dumps(po.os_shop_view()))
        self.confirm(shop, "shop_update", order=str(po.id), step="started")
        self.assertEqual(so.os_path()["key"], "making")
        self.confirm(shop, "shop_update", order=str(po.id), step="problem", expected="2027-02-20", note="Machine down")
        self.assertIn("problem or delay", so.os_path()["problem"])
        self.assertTrue(so.activity_ids.filtered(lambda a: "check the buyer's date" in a.summary))
        seen = json.dumps(buyer(op="do", do="track"))
        self.assertIn("problem or delay", seen)
        self.assertNotIn("Machine down", seen)
        self.confirm(shop, "shop_update", order=str(po.id), step="sent", note="VRL 12345")
        self.assertEqual((so.os_path()["key"], so.os_path()["problem"]), ("testing", None))
        self.receive(po.picking_ids)

        # 8. inspection: a failed report holds the order, a passed one moves it on
        report = self.env["os.inspection"].create({"sale_id": so.id, "purchase_id": po.id, "supplier_id": self.shop.id, "line_ids": [
            Command.create({"characteristic": "Bore", "result": "fail"})]})
        self.assertIn("did not pass", so.os_path()["problem"])
        self.assertEqual(so.os_path()["key"], "testing")
        report.line_ids.result = "pass"
        self.assertEqual(so.os_path()["key"], "ready")

        # 9. shipped
        self.env["stock.quant"]._update_available_quantity(self.part, so.warehouse_id.lot_stock_id, 100)
        delivery = so.picking_ids
        delivery.write({"os_carrier": "Blue Dart", "os_tracking_ref": "BD-991"})
        res = self.confirm(buyer, "order_note", order=str(so.id), about="arrived", message="Got them")
        self.assertIn("not marked as shipped yet", self.text(res))
        self.assertFalse(so.os_update_ids)
        delivery.action_assign()
        self.receive(delivery)
        self.assertEqual(so.os_path()["key"], "shipped")
        res = buyer(op="do", do="track")
        self.assertIn("BD-991", self.text(res))
        self.assertTrue(self.card(res, "steps"))
        self.assertIn("Certificate of conformance", json.dumps(self.card(res, "links")))
        for secret in ("Secret Shop", po.name, "640"):
            self.assertNotIn(secret, json.dumps(res))

        # 10. delivered, said by the buyer
        self.confirm(buyer, "order_note", order=str(so.id), about="arrived", message="All 100 received")
        self.assertEqual(so.os_path()["key"], "delivered")

        # 11-12. invoiced, paid, closed
        invoice = so._create_invoices()
        invoice.action_post()
        self.assertEqual(so.os_path()["key"], "invoiced")
        self.assertIn(invoice.name, json.dumps(so.os_buyer_view()["to_pay"]))
        self.env["account.payment.register"].with_context(active_model="account.move", active_ids=invoice.ids).create({})._create_payments()
        path = so.os_path()
        self.assertEqual((path["key"], path["number"]), ("closed", 12))
        self.assertEqual({s["state"] for s in path["steps"]}, {"done"})
        self.assertFalse(so.os_buyer_view()["to_pay"])

    def chat_again(self, talk):
        """A new greeting for someone already known."""
        text, cards = self.env["akbar.brain"]._hello(talk.record)
        return [text, cards]

    def test_visitor_enquiry_becomes_a_lead(self):
        talk = self.chat(page="/drones/")
        res = talk(op="form", form="enquiry", values={"need": "Brackets", "quantity": "50"})
        self.assertEqual(self.card(res, "form")["missing"], ["Your name", "Company", "Work email"])
        out = self.text(self.confirm(talk, "enquiry", need="Brackets <script>", quantity="50", name="Ravi", company="Ravi Labs", email="asha@vega.test"))
        lead = self.env["crm.lead"].search([("partner_name", "=", "Ravi Labs")])
        self.assertIn("R%05d" % lead.id, out)
        self.assertNotIn("<script>", lead.description)
        self.assertFalse(lead.partner_id == self.buyer or self.env["sale.order"].search([("partner_id", "=", self.asha.id)]))
        mail = self.env["mail.mail"].search([("email_to", "=", "asha@vega.test")])
        self.assertNotIn("48", mail.body_html)
        self.assertTrue(self.env["mail.mail"].search([("email_to", "=", "team@example.test")]))
        # typing an email in a form proves nothing: orders stay hidden
        self.assertTrue(self.card(talk(op="do", do="track"), "verify"))

    def test_strangers_see_nothing(self):
        so = self.order()
        so.action_confirm()
        talk = self.chat()
        self.script(looks("track_order", order=so.name), says("Please check your email first."))
        res = talk(op="say", text="Where is %s? My email is asha@vega.test" % so.name)
        self.assertNotIn("Motor mount", json.dumps(res))
        self.assertTrue(self.card(res, "verify"))
        self.assertFalse(talk(op="do", do="order:%d" % so.id)["ok"])
        self.assertFalse(talk(op="form", form="order_note", values={"order": str(so.id)})["ok"])

    def test_one_buyer_cannot_open_anothers_order(self):
        so = self.order()
        so.action_confirm()
        self.env["res.partner"].create({"name": "Eve", "email": "eve@other.test"})
        talk = self.chat()
        self.check_email(talk, "eve@other.test")
        self.script(looks("track_order", order=so.name), says("I can't find it."))
        self.assertNotIn("Motor mount", json.dumps(talk(op="say", text="Where is %s" % so.name)))
        self.assertIn("No such order", talk.record.message_ids[-1].tool_log)

    def test_a_colleague_without_a_login_sees_only_their_own(self):
        so = self.order()
        so.action_confirm()
        self.env["res.partner"].create({"name": "Dev", "parent_id": self.buyer.id, "email": "dev@vega.test"})
        talk = self.chat()
        self.check_email(talk, "dev@vega.test")
        self.assertNotIn(so.name, json.dumps(talk(op="do", do="track")))
        new_test_user(self.env, "dev@vega.test", groups="base.group_portal").partner_id.parent_id = self.buyer
        talk = self.chat()
        self.check_email(talk, "dev@vega.test")
        self.assertEqual(talk.record.partner_id.user_ids.login, "dev@vega.test")
        self.assertIn(so.name, json.dumps(talk(op="do", do="track")))

    def test_a_draft_we_made_is_not_shown(self):
        so = self.order()
        self.assertNotIn(so.name, json.dumps(self.as_buyer()(op="do", do="track")))

    def test_shop_rules(self):
        job = self.env["os.supplier.job"].create({"title": "Big one", "quantity": 5, "min_trust": "trusted", "state": "open"})
        talk = self.as_shop()
        self.assertNotIn(job.name, json.dumps(talk(op="do", do="jobs")))
        res = talk(op="form", form="supplier_quote", values={"job": str(job.id), "unit_price": "5", "lead_days": "3"})
        self.assertIn("Job", self.card(res, "form")["missing"])
        stranger = self.env["purchase.order"].create({"partner_id": self.buyer.id, "order_line": [
            Command.create({"product_id": self.part.id, "product_qty": 1, "price_unit": 1})]})
        stranger.button_confirm()
        self.assertFalse(talk(op="form", form="shop_update", values={"order": str(stranger.id), "step": "started"})["ok"])

    def test_rough_estimate(self):
        turning = {"process": "CNC turning", "material": "EN8 steel", "weight_kg": 0.5, "quantity": 100}
        self.script(looks("rough_estimate", **turning), says("It would be about ₹50,000."), looks("rough_estimate", **turning),
                    says("A rough estimate is ₹15,750 to ₹26,250. It is not a quote."))
        talk = self.chat()
        out = self.text(talk(op="say", text="price for 100 shafts?"))
        self.assertNotIn("50,000", out)  # no rate on file, so the AI's own number is cut
        self.env["akbar.rate"].create([
            {"process": "CNC turning", "material": "EN8", "setup": 1000, "per_kg": 400},
            {"process": "CNC turning", "material": "EN24", "setup": 9000, "per_kg": 900}])
        res = talk(op="say", text="and now?")
        self.assertIn("15,750", self.text(res))
        self.assertIn("15,750", json.dumps(self.card(res, "list")))

    def test_catalogue(self):
        self.env["product.template"].create({"name": "Deep groove bearing", "default_code": "6204-2RS", "list_price": 123.5, "is_published": True})
        self.script(looks("find_catalogue_part", text="2RS 6204"), says("We sell it at ₹123.50 before GST."))
        res = self.chat()(op="say", text="6204 bearing price")
        self.assertIn("123.50", self.text(res))
        self.assertTrue(self.card(res, "links"))

    def test_advance_invoice_does_not_close_an_order(self):
        so = self.order()
        so.action_confirm()
        wiz = self.env["sale.advance.payment.inv"].with_context(active_model="sale.order", active_ids=so.ids).create(
            {"advance_payment_method": "percentage", "amount": 30})
        wiz.create_invoices()
        so.invoice_ids.action_post()
        self.env["account.payment.register"].with_context(active_model="account.move", active_ids=so.invoice_ids.ids).create({})._create_payments()
        self.assertEqual(so.os_path()["key"], "confirmed")

    def test_order_numbers_that_look_alike(self):
        so = self.order(name="S0001")
        so.action_confirm()
        po = self.env["purchase.order"].create({"partner_id": self.shop.id, "origin": "S00012", "order_line": [
            Command.create({"product_id": self.part.id, "product_qty": 1, "price_unit": 1})]})
        self.assertFalse(so.os_shop_orders())
        po.origin = "JOB/0001, S0001"
        self.assertEqual(so.os_shop_orders(), po)

    def test_ai_written_jobs_stay_linked(self):
        so = self.order()
        wiz = self.env["os.ai.requirement"].create({"order_id": so.id, "text": "x", "line_ids": [
            Command.create({"use": True, "kind": "custom", "description": "Plate", "quantity": 3, "make_job": True})]})
        wiz.action_add()
        self.assertEqual(so.os_job_ids.title, "Plate")

    def test_stuck_orders_get_one_todo(self):
        so = self.order()
        so.action_confirm()
        self.assertEqual(so.os_path()["key"], "confirmed")
        so.date_order = fields.Datetime.now() - timedelta(days=3)
        self.env["sale.order"]._os_chase()
        self.env["sale.order"]._os_chase()
        self.assertEqual(len(so.activity_ids.filtered(lambda a: a.summary.startswith("Move this order on"))), 1)

    def test_team_view(self):
        so = self.order()
        so.action_confirm()
        user = new_test_user(self.env, "akbar_sales", groups="sales_team.group_sale_manager,purchase.group_purchase_user")
        self.authenticate("akbar_sales", "akbar_sales")
        self.script(looks("order_path", order=so.name), says("It waits for us to place it."))
        talk = self.chat("/akbar/v1")
        res = talk(op="say", text="where is %s" % so.name)
        self.assertEqual(self.card(res, "steps")["steps"][3]["state"], "now")
        self.assertIn(so.name, json.dumps(talk(op="do", do="stuck")))
        self.assertTrue(user)

    def test_portal_login_needs_no_code(self):

        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Asha Rao", "login": "asha@vega.test", "password": "asha-pass-1", "partner_id": self.asha.id,
            "group_ids": [Command.set([self.env.ref("base.group_portal").id])]})
        so = self.order()
        so.action_quotation_sent()
        self.authenticate(user.login, "asha-pass-1")
        talk = self.chat("/akbar/v1", page="/my")
        self.assertEqual(talk.record.channel, "portal")
        self.assertIn("ready to approve", json.dumps(talk.first))
