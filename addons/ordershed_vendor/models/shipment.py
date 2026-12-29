# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""A shop's shipment to OrderShed: what is inside, the boxes, the transporter. It fills the goods receipt our team works from."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class Shipment(models.Model):
    _name = "os.vendor.shipment"
    _description = "Shipment from a shop"
    _order = "id desc"

    name = fields.Char(default="New", readonly=True, copy=False)
    purchase_id = fields.Many2one("purchase.order", "Shop order", required=True, ondelete="cascade", index=True)
    supplier_id = fields.Many2one(related="purchase_id.partner_id", store=True)
    state = fields.Selection([("packed", "Packed"), ("sent", "On the way"), ("received", "Received"), ("cancel", "Cancelled")], default="packed", required=True, index=True)
    line_ids = fields.One2many("os.vendor.shipment.line", "shipment_id", "What is inside")
    box_ids = fields.One2many("os.vendor.box", "shipment_id", "Boxes")
    carrier = fields.Char("Transporter")
    tracking = fields.Char("Tracking or LR no.")
    vehicle = fields.Char("Vehicle no.")
    eway = fields.Char("E-way bill no.")
    eta = fields.Date("Expected to arrive")
    sent_on = fields.Datetime(readonly=True)
    received_on = fields.Datetime(readonly=True)
    weight = fields.Float("Total kg", compute="_compute_weight")

    @api.depends("box_ids.weight")
    def _compute_weight(self):
        for s in self:
            s.weight = sum(s.box_ids.mapped("weight"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("os.vendor.shipment") or "New"
        return super().create(vals_list)

    @api.model
    def _make(self, po, quantities, boxes):
        """quantities: {order line id: qty}; boxes: [{contents, qty, weight, length, width, height}]"""
        if not po._os_open_for_shop():
            raise UserError("Accept the order first.")
        missing = po._os_missing_files()
        if missing:
            raise UserError("Upload these before shipping: %s." % ", ".join(missing))
        lines = []
        for line in po.order_line.filtered(lambda l: not l.display_type):
            qty = quantities.get(line.id) or 0
            if qty < 0 or qty > line._os_to_ship() + 1e-6:
                raise UserError("You can ship at most %g of %s." % (line._os_to_ship(), line.name))
            if qty:
                lines.append((0, 0, {"line_id": line.id, "qty": qty}))
        if not lines:
            raise UserError("Enter how many pieces you are sending.")
        boxes = [b for b in boxes if b.get("contents")]
        if not boxes:
            raise UserError("Add at least one box and what is inside.")
        return self.create({"purchase_id": po.id, "line_ids": lines, "box_ids": [(0, 0, dict(b, number=n)) for n, b in enumerate(boxes[:200], 1)]})

    def _send(self, vals, who):
        self.ensure_one()
        if self.state != "packed":
            raise UserError("This shipment has already left.")
        if not vals.get("carrier") or not (vals.get("tracking") or vals.get("vehicle")):
            raise UserError("Enter the transporter, and a tracking number or vehicle number.")
        self.write(dict(vals, state="sent", sent_on=fields.Datetime.now()))
        po = self.purchase_id
        po._os_update("sent", "%s, %s" % (self.name, " ".join(filter(None, [self.carrier, self.tracking or self.vehicle]))), None, who)
        receipt = po.picking_ids.filtered(lambda p: p.picking_type_code == "incoming" and p.state not in ("done", "cancel"))[:1]
        if receipt:
            receipt.write({"os_carrier": self.carrier, "os_tracking_ref": self.tracking or self.name, "os_vehicle_no": self.vehicle})
            self.env["os.carton"].create([{"picking_id": receipt.id, "contents": b.contents, "qty": b.qty, "gross_kg": b.weight, "length_cm": b.length,
                                           "width_cm": b.width, "height_cm": b.height} for b in self.box_ids])
        po._os_todo("Shipment %s is on the way" % self.name, "%s %s%s" % (self.carrier, self.tracking or self.vehicle or "", ", expected %s" % self.eta if self.eta else ""))

    def _cancel(self):
        self.ensure_one()
        if self.state != "packed":
            raise UserError("Only a shipment that has not left can be cancelled.")
        self.state = "cancel"

    def _box_code(self, box):
        return "%s-B%02d" % (self.name.replace("/", "-"), box.number)

    def _barcode(self, value):
        return self.env["stock.picking"].os_barcode_src(value)

    def _ship_to(self):
        return self.purchase_id.picking_type_id.warehouse_id.partner_id or self.purchase_id.company_id.partner_id


class ShipmentLine(models.Model):
    _name = "os.vendor.shipment.line"
    _description = "Shipment line"

    shipment_id = fields.Many2one("os.vendor.shipment", required=True, ondelete="cascade", index=True)
    line_id = fields.Many2one("purchase.order.line", "Part", required=True, ondelete="cascade", index=True)
    qty = fields.Float("Quantity", required=True)


class Box(models.Model):
    _name = "os.vendor.box"
    _description = "Box in a shipment"
    _order = "number"

    shipment_id = fields.Many2one("os.vendor.shipment", required=True, ondelete="cascade", index=True)
    number = fields.Integer("Box")
    contents = fields.Char("What is inside", required=True)
    qty = fields.Float("Pieces")
    weight = fields.Float("Kg")
    length = fields.Float("L cm")
    width = fields.Float("W cm")
    height = fields.Float("H cm")


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    os_shipped_ids = fields.One2many("os.vendor.shipment.line", "line_id")

    def _os_to_ship(self):
        self.ensure_one()
        gone = sum(self.sudo().os_shipped_ids.filtered(lambda l: l.shipment_id.state != "cancel").mapped("qty"))
        return max(self.product_qty - gone, 0.0)


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    os_shipment_ids = fields.One2many("os.vendor.shipment", "purchase_id", "Shipments")

    def _os_shipments_received(self):
        """Mark shipments as received, oldest first, as far as the received quantities reach."""
        for po in self.sudo():
            got = {l.id: l.qty_received for l in po.order_line}
            for s in po.os_shipment_ids.filtered(lambda s: s.state in ("sent", "received")).sorted("id"):
                if any(got.get(l.line_id.id, 0) + 1e-6 < l.qty for l in s.line_ids):
                    break
                for l in s.line_ids:
                    got[l.line_id.id] -= l.qty
                if s.state == "sent":
                    s.write({"state": "received", "received_on": fields.Datetime.now()})


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _action_done(self):
        res = super()._action_done()
        self.filtered(lambda p: p.picking_type_code == "incoming" and p.state == "done").purchase_id._os_shipments_received()
        return res
