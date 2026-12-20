from odoo import fields, models


class OsHsCode(models.TransientModel):
    _name = "os.hs.code"
    _description = "Suggest an HS code"

    product_tmpl_id = fields.Many2one("product.template", required=True)
    code = fields.Char("Suggested code")
    reason = fields.Text(readonly=True)
    alternatives = fields.Text(readonly=True)
    state = fields.Selection([("ask", "Ask"), ("review", "Review")], default="ask")

    def action_suggest(self):
        self.ensure_one()
        p = self.product_tmpl_id
        ans = self.env["os.ai"].ask_json(
            "You suggest Indian ITC-HS codes (8 digits) for industrial parts for export and GST paperwork. "
            "Be careful: parts of machines are often classified with the machine (chapter 84/85) or by material "
            "(chapter 73 steel, 76 aluminium, 39 plastics). Say when it is unclear. A person checks your answer.",
            "Part: %s\nInternal ref: %s\nDescription: %s\nCategory: %s\n\n"
            'Return {"code": "8 digits", "reason": "two short lines", "alternatives": ["code - when it applies"]}' % (
                p.name, p.default_code or "", p.description_sale or p.description or "", p.categ_id.display_name))
        self.write({
            "code": "".join(ch for ch in str(ans.get("code") or "") if ch.isdigit())[:8],
            "reason": ans.get("reason") or "",
            "alternatives": "\n".join(ans.get("alternatives") or []),
            "state": "review",
        })
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form", "target": "new"}

    def action_apply(self):
        self.ensure_one()
        self.product_tmpl_id.write({
            "l10n_in_hsn_code": self.code,
            "os_hs_note": "AI suggested, checked by %s: %s" % (self.env.user.name, (self.reason or "")[:150]),
        })
        return {"type": "ir.actions.act_window_close"}
