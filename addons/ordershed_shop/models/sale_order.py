from odoo import fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    os_quoted = fields.Boolean(
        string="Quoted price",
        help="Made-to-order line priced by OrderShed. The shop never reprices it from the pricelist.",
        copy=True,
    )
    os_pending_id = fields.Many2one("os.cart.pending", string="From waiting line", copy=False, index="btree_not_null")

    def _compute_price_unit(self):
        # A quoted price never comes from the pricelist: not on a pricelist change, not when
        # taxes change at checkout (for example a buyer in another state), not on a quantity edit.
        return super(SaleOrderLine, self.filtered(lambda line: not line.os_quoted))._compute_price_unit()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_pending_ids = fields.One2many("os.cart.pending", "order_id", string="Lines waiting for a price")

    def _get_update_prices_lines(self):
        return super()._get_update_prices_lines().filtered(lambda line: not line.os_quoted)
