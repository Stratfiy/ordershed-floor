from unittest.mock import patch

from odoo import Command
from odoo.tests import HttpCase, TransactionCase, tagged

REPORTS = {
    "sale.order": ["ordershed_docs.report_requirement", "ordershed_docs.report_acknowledgement"],
    "os.supplier.job": ["ordershed_docs.report_job_rfq", "ordershed_docs.report_job_compare"],
    "stock.picking": ["ordershed_docs.report_grn", "ordershed_docs.report_asn", "ordershed_docs.report_packing",
                      "ordershed_docs.report_labels", "ordershed_docs.report_challan"],
    "os.inspection": ["ordershed_docs.report_inspection", "ordershed_docs.report_coc"],
    "account.move": ["ordershed_docs.report_commercial_invoice"],
}


def fake_ai(answer):
    def _post(self, payload, key):
        import json
        return {"content": [{"type": "text", "text": json.dumps(answer)}]}
    return _post


@tagged("post_install", "-at_install")
class TestDocs(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_str("ordershed.ai_api_key", "test-key")
        cls.buyer = cls.env["res.partner"].create({
            "name": "Test Buyer GmbH", "is_company": True, "country_id": cls.env.ref("base.de").id, "city": "Stuttgart"})
        cls.supplier = cls.env["res.partner"].create({"name": "Test Shop", "is_company": True, "os_trust": "verified"})
        cls.bearing = cls.env["product.product"].create({
            "name": "Bearing 6204-2RS", "default_code": "6204-2RS", "sale_ok": True, "is_storable": True, "list_price": 120})

    def _order(self):
        return self.env["sale.order"].create({
            "partner_id": self.buyer.id, "client_order_ref": "PO-88213",
            "order_line": [Command.create({"product_id": self.bearing.id, "product_uom_qty": 240})]})

    def test_ai_reads_requirement(self):
        so = self.env["sale.order"].create({"partner_id": self.buyer.id})
        answer = {"lines": [
            {"description": "Deep groove ball bearing", "part_number": "6204-2RS", "quantity": 240, "unit": "pcs",
             "kind": "catalogue", "confidence": 0.9},
            {"description": "Motor housing", "part_number": "MH-12", "quantity": 120, "unit": "pcs", "kind": "custom",
             "material": "AL 6061-T6", "process": "CNC milling", "question": "Which revision of the drawing?", "confidence": 0.7},
        ], "buyer_notes": "Needs delivery to Stuttgart."}
        with patch.object(type(self.env["os.ai"]), "_post", fake_ai(answer)):
            wiz = self.env["os.ai.requirement"].create({"order_id": so.id, "text": "240 6204-2RS, 120 housings MH-12"})
            wiz.action_read()
        self.assertEqual(len(wiz.line_ids), 2)
        wiz.line_ids.filtered(lambda l: l.kind == "custom").make_job = True
        jobs_before = self.env["os.supplier.job"].search_count([])
        wiz.action_add()
        self.assertEqual(len(so.order_line), 2)
        self.assertIn(self.bearing, so.order_line.product_id)
        self.assertIn(self.env.ref("ordershed_supplier.product_made_to_drawing"), so.order_line.product_id)
        self.assertEqual(self.env["os.supplier.job"].search_count([]), jobs_before + 1)

    def test_ai_summary_and_hs(self):
        so = self._order()
        with patch.object(type(self.env["os.ai"]), "_post", fake_ai({"summary": "240 bearings.", "open_questions": ["Date?"]})):
            so.action_os_ai_summary()
        self.assertIn("Date?", so.os_ai_summary)
        tmpl = self.bearing.product_tmpl_id
        with patch.object(type(self.env["os.ai"]), "_post", fake_ai({"code": "8482.10.11", "reason": "Ball bearings", "alternatives": []})):
            wiz = self.env["os.hs.code"].create({"product_tmpl_id": tmpl.id})
            wiz.action_suggest()
            wiz.action_apply()
        self.assertEqual(tmpl.l10n_in_hsn_code, "84821011")

    def test_no_key_is_a_clear_error(self):
        self.env["ir.config_parameter"].sudo().set_str("ordershed.ai_api_key", "")
        with self.assertRaisesRegex(Exception, "AI is not set up"):
            self.env["os.ai"].ask_json("x", "y")

    def test_export_flag_and_cartons_and_inspection(self):
        so = self._order()
        self.assertTrue(so.os_is_export)
        so.os_port_loading = "Chennai"
        so.action_confirm()
        pick = so.picking_ids[:1]
        self.env["os.carton"].create([{"picking_id": pick.id, "contents": "Bearings", "qty": 120, "gross_kg": 9},
                                      {"picking_id": pick.id, "contents": "Bearings", "qty": 120, "gross_kg": 9}])
        self.assertEqual(pick.os_carton_ids.mapped("number"), [1, 2])
        self.assertEqual(pick.os_gross_kg, 18)
        self.assertTrue(pick.os_carton_code(pick.os_carton_ids[1]).endswith("-C02"))
        pick.action_os_new_inspection()
        ins = pick.os_inspection_ids
        self.assertEqual(ins.sale_id, so)
        ins.write({"line_ids": [Command.create({"characteristic": "Bore", "result": "pass"}),
                                Command.create({"characteristic": "Width", "result": "conditional"})]})
        self.assertEqual(ins.result, "conditional")

    def test_every_document_renders(self):
        so = self._order()
        so.os_ai_summary = "240 bearings for Stuttgart."
        so.action_confirm()
        pick = so.picking_ids[:1]
        self.env["os.carton"].create({"picking_id": pick.id, "contents": "Bearings", "qty": 240, "gross_kg": 18})
        ins = self.env["os.inspection"].create({"picking_id": pick.id, "sale_id": so.id,
                                                "line_ids": [Command.create({"characteristic": "Bore", "result": "pass"})]})
        job = self.env["os.supplier.job"].create({"title": "Motor housing", "quantity": 120})
        self.env["os.supplier.quote"].create({"job_id": job.id, "supplier_id": self.supplier.id, "unit_price": 410, "lead_days": 12})
        inv = so._create_invoices()
        receipt = self.env["stock.picking"].create({
            "partner_id": self.supplier.id, "picking_type_id": self.env.ref("stock.picking_type_in").id,
            "move_ids": [Command.create({"product_id": self.bearing.id, "product_uom_qty": 10,
                                         "location_id": self.env.ref("stock.stock_location_suppliers").id,
                                         "location_dest_id": self.env.ref("stock.stock_location_stock").id})]})
        recs = {"sale.order": so, "os.supplier.job": job, "stock.picking": pick | receipt,
                "os.inspection": ins, "account.move": inv}
        Report = self.env["ir.actions.report"]
        for model, names in REPORTS.items():
            for name in names:
                html, _ = Report._render_qweb_html(name, recs[model].ids)
                self.assertTrue(html, name)
        inv.action_post()
        pay = self.env["account.payment.register"].with_context(active_model="account.move", active_ids=inv.ids).create({})._create_payments()
        html = Report._render_qweb_html("ordershed_docs.report_payment_doc", pay.ids)[0]
        self.assertIn(b"Payment receipt", html)
        self.assertIn(inv.name.encode(), html)
        bill = self.env["account.move"].create({"move_type": "in_invoice", "partner_id": self.supplier.id, "invoice_date": "2026-12-01",
            "ref": "SHOP-INV-7", "invoice_line_ids": [Command.create({"name": "Housings", "quantity": 1, "price_unit": 1000})]})
        bill.action_post()
        bank = self.env["res.partner.bank"].create({"partner_id": self.supplier.id, "account_number": "998877665544", "bank_name": "SBI", "allow_out_payment": True})
        out = self.env["account.payment.register"].with_context(active_model="account.move", active_ids=bill.ids).create({"partner_bank_id": bank.id})._create_payments()
        html = Report._render_qweb_html("ordershed_docs.report_payment_doc", out.ids)[0]
        self.assertIn(b"Remittance advice", html)
        self.assertIn(b"SHOP-INV-7", html)
        self.assertIn(b"5544", html)
        batch = self.env["os.payout.batch"].create({})
        self.assertIn(b"None yet", Report._render_qweb_html("ordershed_docs.report_payout_advices", batch.ids)[0])
        self.assertIn(b"Stuttgart", Report._render_qweb_html("ordershed_docs.report_requirement", so.ids)[0])
        self.assertIn(b"data:image/png", Report._render_qweb_html("ordershed_docs.report_labels", pick.ids)[0])


@tagged("post_install", "-at_install")
class TestPortalDocuments(HttpCase):

    def test_buyer_downloads_order_documents(self):
        buyer = self.env["res.partner"].create({"name": "Portal Buyer", "email": "pb@example.com"})
        p = self.env["product.product"].create({"name": "Part", "is_storable": True, "list_price": 10})
        so = self.env["sale.order"].create({"partner_id": buyer.id, "order_line": [Command.create({"product_id": p.id, "product_uom_qty": 2})]})
        so.action_confirm()
        out = so.picking_ids[:1]
        ins = self.env["os.inspection"].create({"picking_id": out.id, "sale_id": so.id,
                                                "line_ids": [Command.create({"characteristic": "Bore", "result": "pass"})]})
        failed = self.env["os.inspection"].create({"sale_id": so.id, "line_ids": [Command.create({"characteristic": "Bore", "result": "fail"})]})
        out.move_ids.quantity = 2
        out.button_validate()
        docs = so.os_portal_documents()
        kinds = {d["kind"] for d in docs}
        self.assertEqual(kinds, {"ack", "inspection", "coc", "asn", "packing"})
        self.assertNotIn(failed.id, [d["res_id"] for d in docs if d["kind"] == "inspection"])
        insp = next(d for d in docs if d["kind"] == "inspection")
        self.assertEqual(insp["res_id"], ins.id)
        resp = self.url_open(insp["url"])
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers["Content-Type"], "application/pdf")
        # Wrong token: no document
        bad = self.url_open(insp["url"].split("access_token=")[0] + "access_token=wrong", allow_redirects=False)
        self.assertNotEqual(bad.headers.get("Content-Type"), "application/pdf")
        # A document that is not this order's is refused
        other = self.url_open("/my/orders/%s/documents/inspection/%s?access_token=%s" % (so.id, failed.id, so.access_token))
        self.assertEqual(other.status_code, 404)
