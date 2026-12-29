# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The seller's stock: every change is kept, from orders, scans, uploads or a count."""
from odoo import api, fields, models
from odoo.exceptions import UserError

KINDS = [("added", "Added"), ("removed", "Taken out"), ("counted", "Counted"), ("sold", "Sold on OrderShed"), ("returned", "Order declined, put back")]


class Listing(models.Model):
    _inherit = "os.seller.listing"

    min_stock = fields.Float("Tell me when below")
    low = fields.Boolean(compute="_compute_low", store=True)
    move_ids = fields.One2many("os.listing.move", "listing_id", "Stock history")

    @api.depends("stock_qty", "min_stock")
    def _compute_low(self):
        for item in self:
            item.low = item.min_stock > 0 and item.stock_qty <= item.min_stock

    @api.model_create_multi
    def create(self, vals_list):
        items = super().create(vals_list)
        items.filtered("stock_qty")._log({}, "counted")
        return items

    def write(self, vals):
        before = {i.id: i.stock_qty for i in self} if "stock_qty" in vals else None
        res = super().write(vals)
        if before is not None:
            self._log(before, self.env.context.get("os_stock_kind") or "counted")
        return res

    def _log(self, before, kind):
        who = self.env.context.get("os_stock_who") or self.env.user.name
        self.env["os.listing.move"].sudo().create([{
            "listing_id": i.id, "kind": kind, "change": i.stock_qty - before.get(i.id, 0), "after": i.stock_qty, "who": who, "note": self.env.context.get("os_stock_note")}
            for i in self if i.stock_qty != before.get(i.id, 0)])

    def _stock_change(self, kind, qty, who, note=None):
        """added, removed, counted or returned. Locked, so two people at once both count."""
        self.ensure_one()
        if kind not in ("added", "removed", "counted", "returned") or not 0 <= qty < 1e8 or (kind != "counted" and not qty):
            raise UserError("Please enter a quantity above zero.")
        item = self.sudo().with_context(os_stock_kind=kind, os_stock_who=(who or "")[:120], os_stock_note=(note or "")[:200])
        item.flush_recordset(["stock_qty"])
        self.env.cr.execute("SELECT stock_qty FROM os_seller_listing WHERE id = %s FOR UPDATE", [item.id])
        item.invalidate_recordset(["stock_qty"])
        after = {"added": item.stock_qty + qty, "returned": item.stock_qty + qty, "removed": item.stock_qty - qty, "counted": qty}[kind]
        if after < 0:
            raise UserError("Only %g are in stock." % item.stock_qty)
        item.write({"stock_qty": after, "stock_updated": fields.Datetime.now()})

    @api.model
    def _seller_values(self, vals):
        clean = super()._seller_values(vals)
        if vals.get("min_stock") not in (None, ""):
            clean["min_stock"] = max(float(vals["min_stock"]), 0.0)
        return clean


class ListingMove(models.Model):
    _name = "os.listing.move"
    _description = "Seller stock change"
    _order = "id desc"

    listing_id = fields.Many2one("os.seller.listing", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(KINDS, required=True)
    change = fields.Float()
    after = fields.Float("Stock after")
    who = fields.Char()
    note = fields.Char()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _os_order_from_sellers(self):
        for order in self:
            super(SaleOrder, order.with_context(os_stock_kind="sold", os_stock_who="OrderShed", os_stock_note=order.name))._os_order_from_sellers()
