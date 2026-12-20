from odoo import api, fields, models

RESULT = [("pass", "Passed"), ("conditional", "Accepted with deviation"), ("fail", "Rejected")]


class OsInspection(models.Model):
    _name = "os.inspection"
    _description = "Inspection report"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char("Report no.", default="New", readonly=True, copy=False)
    picking_id = fields.Many2one("stock.picking", "Transfer", index=True,
                                 help="The goods receipt from the supplier, or the delivery to the buyer.")
    sale_id = fields.Many2one("sale.order", "Buyer order", index=True)
    purchase_id = fields.Many2one("purchase.order", "Supplier order", index=True)
    supplier_id = fields.Many2one("res.partner", "Made by", help="Never printed on buyer documents.")
    product_id = fields.Many2one("product.product", "Part")
    part_description = fields.Char("Part description")
    drawing_ref = fields.Char("Drawing / revision")
    lot_qty = fields.Float("Lot quantity")
    sample_qty = fields.Float("Checked")
    inspector_id = fields.Many2one("res.users", default=lambda self: self.env.user)
    date = fields.Date(default=fields.Date.context_today)
    line_ids = fields.One2many("os.inspection.line", "inspection_id", "Checks", copy=True)
    result = fields.Selection(RESULT, compute="_compute_result", store=True, readonly=False, tracking=True)
    note = fields.Text()
    photo_ids = fields.Many2many("ir.attachment", string="Photos and certificates")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("os.inspection") or "New"
        return super().create(vals_list)

    @api.depends("line_ids.result")
    def _compute_result(self):
        for rec in self:
            res = rec.line_ids.mapped("result")
            rec.result = ("fail" if "fail" in res else "conditional" if "conditional" in res
                          else "pass" if res else rec.result)

    @api.onchange("picking_id")
    def _onchange_picking(self):
        p = self.picking_id
        if p:
            self.purchase_id = p.purchase_id or self.purchase_id
            self.sale_id = p.sale_id or self.sale_id
            mv = p.move_ids[:1]
            self.product_id = mv.product_id
            self.part_description = mv.description_picking or mv.product_id.display_name
            self.lot_qty = mv.product_uom_qty
            if p.picking_type_code == "incoming":
                self.supplier_id = p.partner_id.commercial_partner_id


class OsInspectionLine(models.Model):
    _name = "os.inspection.line"
    _description = "Inspection check"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    inspection_id = fields.Many2one("os.inspection", required=True, ondelete="cascade")
    characteristic = fields.Char("What was checked", required=True)
    nominal = fields.Char("Spec")
    tolerance = fields.Char()
    measured = fields.Char()
    instrument = fields.Char()
    result = fields.Selection(RESULT, default="pass", required=True)
