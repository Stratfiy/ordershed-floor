from collections import defaultdict

from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_confirm(self):
        res = super().action_confirm()
        self._os_order_from_sellers()
        return res

    def _os_order_from_sellers(self):
        """For each shop whose listed products were sold: one draft purchase order (for our review),
        and the shop's stock is reduced so the next buyer sees what is left."""
        Listing = self.env["os.seller.listing"].sudo()
        for order in self:
            per_seller = defaultdict(list)
            for line in order.order_line.filtered(lambda l: not l.display_type and l.product_id):
                item = Listing.search([("product_tmpl_id", "=", line.product_id.product_tmpl_id.id),
                                       ("state", "=", "live")], order="price", limit=1)
                if item:
                    per_seller[item.seller_id].append((line, item))
            for seller, pairs in per_seller.items():
                po = self.env["purchase.order"].sudo().create({
                    "partner_id": seller.id, "origin": order.name, "company_id": order.company_id.id,
                    "order_line": [fields.Command.create({
                        "product_id": line.product_id.id, "product_qty": line.product_uom_qty,
                        "price_unit": item.price, "name": "%s (%s)" % (item.name, item.part_number),
                    }) for line, item in pairs],
                })
                po.message_post(body=self.env._("From buyer order %s.", order.name))
                for line, item in pairs:
                    item.write({"stock_qty": max(item.stock_qty - line.product_uom_qty, 0.0),
                                "stock_updated": fields.Datetime.now()})
