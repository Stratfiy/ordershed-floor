from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    os_carton_ids = fields.One2many("os.carton", "picking_id", "Cartons", copy=False)
    os_carton_count = fields.Integer("Number of cartons", compute="_compute_os_totals")
    os_net_kg = fields.Float("Net kg", compute="_compute_os_totals")
    os_gross_kg = fields.Float("Gross kg", compute="_compute_os_totals")
    os_carrier = fields.Char("Transporter")
    os_tracking_ref = fields.Char("Tracking / LR no.")
    os_vehicle_no = fields.Char("Vehicle no.")
    os_inspection_ids = fields.One2many("os.inspection", "picking_id", "Inspections")

    @api.depends("os_carton_ids.net_kg", "os_carton_ids.gross_kg")
    def _compute_os_totals(self):
        for p in self:
            p.os_carton_count = len(p.os_carton_ids)
            p.os_net_kg = sum(p.os_carton_ids.mapped("net_kg"))
            p.os_gross_kg = sum(p.os_carton_ids.mapped("gross_kg"))

    def os_carton_code(self, carton):
        """What the barcode on a carton says: order, then carton number."""
        ref = (self.sale_id.name or self.origin or self.name or "").replace("/", "-")
        return "%s-C%02d" % (ref, carton.number)

    def os_barcode_src(self, value):
        """Barcode as an embedded image, so labels print without the server fetching itself."""
        import base64
        png = self.env["ir.actions.report"].barcode("Code128", value, width=700, height=170, humanreadable=1)
        return "data:image/png;base64," + base64.b64encode(png).decode()

    def action_os_new_inspection(self):
        self.ensure_one()
        insp = self.env["os.inspection"].create({"picking_id": self.id})
        insp._onchange_picking()
        return {"type": "ir.actions.act_window", "res_model": "os.inspection", "res_id": insp.id, "view_mode": "form"}


class OsCarton(models.Model):
    _name = "os.carton"
    _description = "Carton in a shipment"
    _order = "number"

    picking_id = fields.Many2one("stock.picking", required=True, ondelete="cascade", index=True)
    number = fields.Integer("Carton")
    contents = fields.Char("What is inside", required=True)
    qty = fields.Float("Qty")
    net_kg = fields.Float("Net kg")
    gross_kg = fields.Float("Gross kg")
    length_cm = fields.Float("L cm")
    width_cm = fields.Float("W cm")
    height_cm = fields.Float("H cm")

    @api.model_create_multi
    def create(self, vals_list):
        last = {}
        for vals in vals_list:
            pid = vals.get("picking_id")
            if pid not in last:
                last[pid] = max(self.env["stock.picking"].browse(pid).os_carton_ids.mapped("number") or [0])
            if not vals.get("number"):
                vals["number"] = last[pid] + 1
            last[pid] = max(last[pid], vals["number"])
        return super().create(vals_list)
