from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_is_seller = fields.Boolean(
        "Sells on OrderShed",
        help="Lets this shop's portal users list products, prices and stock under My account > Your catalogue.",
    )
    os_listing_ids = fields.One2many("os.seller.listing", "seller_id", "Catalogue")


class ResCompany(models.Model):
    _inherit = "res.company"

    os_markup_percent = fields.Float(
        "Markup on shop prices (%)", default=15.0,
        help="Added to the shop's price (before GST) to make the price buyers see.",
    )
