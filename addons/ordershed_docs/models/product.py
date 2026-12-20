from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    os_hs_note = fields.Char("HS code note", help="Why this code was picked, and who checked it.")

    def action_os_suggest_hs(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "os.hs.code", "view_mode": "form", "target": "new",
                "context": {"default_product_tmpl_id": self.id}}
