from odoo import api, fields, models
from odoo.exceptions import UserError


class OsCartPending(models.Model):
    """A made-to-order part in a buyer's cart that shops are still pricing.

    It sits beside the cart, not in it, so the buyer can check out the priced lines now.
    When the team sets the price, 'Add to cart' puts it in the buyer's open cart or, if that cart
    was already ordered, in a new quotation for the buyer.
    """

    _name = "os.cart.pending"
    _description = "Made-to-order line waiting for a price"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"

    name = fields.Char("Part", required=True, tracking=True)
    partner_id = fields.Many2one("res.partner", "Buyer", required=True, index=True, tracking=True)
    order_id = fields.Many2one("sale.order", "Cart or order", index=True, ondelete="set null")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    product_id = fields.Many2one(
        "product.product", "Product", required=True,
        default=lambda self: self.env.ref("ordershed_shop.product_made_to_order", raise_if_not_found=False),
    )
    product_qty = fields.Float("Quantity", required=True, default=1.0, digits="Product Unit")
    reference = fields.Char("Quote or drawing ref.")
    note = fields.Text("Details for the shops")
    promised_at = fields.Datetime("Price promised by")
    price_unit = fields.Monetary("Price each", tracking=True)
    lead_days = fields.Integer("Ready in (days)")
    state = fields.Selection(
        [("pending", "Being priced"), ("priced", "Price ready"), ("added", "Added"), ("cancel", "Cancelled")],
        default="pending", required=True, tracking=True,
    )
    line_id = fields.Many2one("sale.order.line", "Order line", readonly=True, copy=False)

    @api.onchange("price_unit")
    def _onchange_price_unit(self):
        if self.state == "pending" and self.price_unit > 0:
            self.state = "priced"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("price_unit", 0) > 0 and vals.get("state", "pending") == "pending":
                vals["state"] = "priced"
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("price_unit", 0) > 0 and "state" not in vals:
            for rec in self.filtered(lambda r: r.state == "pending"):
                super(OsCartPending, rec).write({"state": "priced"})
        return super().write(vals)

    def _os_target_order(self):
        """The buyer's open cart if it is still a draft, otherwise a new quotation."""
        self.ensure_one()
        order = self.order_id
        if order and order.state == "draft":
            return order
        return self.env["sale.order"].create({
            "partner_id": self.partner_id.id,
            "company_id": self.company_id.id,
            "website_id": order.website_id.id if order else False,
        })

    def action_add_to_cart(self):
        for rec in self:
            if rec.state != "priced" or rec.price_unit <= 0:
                raise UserError(self.env._("Set the price on '%s' before adding it.", rec.name))
            order = rec._os_target_order()
            description = rec.name + (f"\n{rec.reference}" if rec.reference else "")
            if rec.lead_days:
                description += self.env._("\nReady in %s days", rec.lead_days)
            line = self.env["sale.order.line"].create({
                "order_id": order.id,
                "product_id": rec.product_id.id,
                "name": description,
                "product_uom_qty": rec.product_qty,
                "price_unit": rec.price_unit,
                "os_quoted": True,
                "os_pending_id": rec.id,
            })
            rec.write({"state": "added", "line_id": line.id, "order_id": order.id})
            order.message_post(body=self.env._("Price ready for %(part)s: added to the order.", part=rec.name))
        return True

    def action_cancel(self):
        self.write({"state": "cancel"})
        return True
