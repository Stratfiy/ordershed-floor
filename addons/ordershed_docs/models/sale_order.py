from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_requirement = fields.Text("Requirement as received", help="The buyer's email, list or notes, pasted as is.")
    os_ai_summary = fields.Text("Requirement summary")
    os_port_loading = fields.Char("Port of loading")
    os_port_discharge = fields.Char("Port of discharge")
    os_final_destination = fields.Char("Final destination")
    os_is_export = fields.Boolean("Export order", compute="_compute_os_is_export", store=True, readonly=False)
    os_inspection_ids = fields.One2many("os.inspection", "sale_id", "Inspections")

    @api.depends("partner_shipping_id.country_id", "partner_id.country_id")
    def _compute_os_is_export(self):
        india = self.env.ref("base.in")
        for so in self:
            country = so.partner_shipping_id.country_id or so.partner_id.country_id
            so.os_is_export = bool(country) and country != india

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        vals.update({
            "os_port_loading": self.os_port_loading,
            "os_port_discharge": self.os_port_discharge,
            "os_final_destination": self.os_final_destination,
            "os_is_export": self.os_is_export,
        })
        return vals

    def action_os_ai_read(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "res_model": "os.ai.requirement", "view_mode": "form", "target": "new",
            "context": {"default_order_id": self.id, "default_text": self.os_requirement or ""},
        }

    def action_os_ai_summary(self):
        for so in self:
            lines = "\n".join("- %s x %s" % (l.product_uom_qty, l.label) for l in so.order_line if not l.display_type)
            ans = self.env["os.ai"].ask_json(
                "You summarise a buyer's parts requirement for a procurement team in India. Plain, short sentences. "
                "No marketing words. Never invent quantities, materials or dates that are not given.",
                "Buyer: %s\nWhat they sent:\n%s\n\nLines on the quote:\n%s\n\n"
                'Return {"summary": "4 to 8 short lines: what, how many, by when, special needs", '
                '"open_questions": ["things we must ask the buyer"]}' % (
                    so.partner_id.commercial_partner_id.name, so.os_requirement or "(none)", lines or "(none)"))
            text = (ans.get("summary") or "").strip()
            qs = [q for q in ans.get("open_questions") or [] if q]
            if qs:
                text += "\n\nTo confirm with the buyer:\n" + "\n".join("- " + q for q in qs)
            so.os_ai_summary = text
        return True

    def os_portal_documents(self):
        """Buyer-safe documents that exist for this order, newest steps last."""
        self.ensure_one()
        docs = []

        def add(kind, label, report, rec, ref):
            docs.append({"kind": kind, "label": label, "report": report, "res_id": rec.id, "ref": ref,
                         "url": "/my/orders/%s/documents/%s/%s?access_token=%s" % (
                             self.id, kind, rec.id, self._portal_ensure_token())})

        if self.state == "sale":
            add("ack", "Order acknowledgement", "ordershed_docs.report_acknowledgement", self, self.name)
        for ins in self.os_inspection_ids.filtered(lambda i: i.result in ("pass", "conditional")):
            add("inspection", "Inspection report", "ordershed_docs.report_inspection", ins, ins.name)
            add("coc", "Certificate of conformance", "ordershed_docs.report_coc", ins, ins.name)
        for pick in self.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing" and p.state == "done"):
            add("asn", "Shipping notice", "ordershed_docs.report_asn", pick, pick.name)
            add("packing", "Packing list", "ordershed_docs.report_packing", pick, pick.name)
        if self.os_is_export:
            for inv in self.invoice_ids.filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice"):
                add("commercial", "Commercial invoice", "ordershed_docs.report_commercial_invoice", inv, inv.name)
        return docs

