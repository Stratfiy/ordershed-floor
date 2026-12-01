# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Purchase and sales orders: which changes make an approval stale.

The standard modules only look at the order itself. Most changes that matter
(quantity, price, a new line) happen on the lines, so the lines report to
their order.
"""
from odoo import api, models


class FloorApprovalLineMixin(models.AbstractModel):
    _name = "floor.approval.line.mixin"
    _description = "Order line that reports changes to its order's approval"

    _floor_line_material = frozenset()

    def _floor_orders(self):
        return self.order_id

    @api.model_create_multi
    def create(self, vals_list):
        orders = self.env[self._fields["order_id"].comodel_name].browse(
            {vals["order_id"] for vals in vals_list if vals.get("order_id")}
        )
        snapshot = orders._floor_scope_snapshot()
        orders._floor_before_line_change()
        lines = super().create(vals_list)
        orders._floor_check_scope(snapshot)
        return lines

    def write(self, vals):
        if not self._floor_line_material & set(vals):
            return super().write(vals)
        orders = self._floor_orders()
        snapshot = orders._floor_scope_snapshot()
        orders._floor_before_line_change()
        res = super().write(vals)
        (orders | self._floor_orders())._floor_check_scope(snapshot)
        return res

    def unlink(self):
        orders = self._floor_orders()
        orders._floor_before_line_change()
        return super().unlink()


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _floor_material_fields(self):
        return {"order_line", "partner_id", "currency_id"}


class PurchaseOrderLine(models.Model):
    _name = "purchase.order.line"
    _inherit = ["purchase.order.line", "floor.approval.line.mixin"]

    _floor_line_material = frozenset(
        {"order_id", "product_id", "product_qty", "price_unit", "discount", "tax_ids", "uom_id"}
    )


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _floor_material_fields(self):
        return {"order_line", "partner_id", "currency_id", "pricelist_id", "payment_term_id"}


class SaleOrderLine(models.Model):
    _name = "sale.order.line"
    _inherit = ["sale.order.line", "floor.approval.line.mixin"]

    _floor_line_material = frozenset(
        {"order_id", "product_id", "product_uom_qty", "price_unit", "discount", "tax_ids", "product_uom_id"}
    )
