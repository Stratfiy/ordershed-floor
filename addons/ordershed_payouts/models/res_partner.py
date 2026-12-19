from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_written_terms = fields.Boolean(
        "Written payment terms signed",
        help="A signed agreement with this supplier fixes the payment date. For micro and small "
             "enterprises the law then allows up to 45 days from acceptance; without one, 15 days.",
    )
