from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_written_terms = fields.Boolean(
        "Written payment terms signed",
        help="A signed agreement with this supplier fixes the payment date. For micro and small "
             "enterprises the law then allows up to 45 days from acceptance; without one, 15 days.",
    )


class ResCompany(models.Model):
    _inherit = "res.company"

    os_payout_days = fields.Integer(
        "Pay shops within (days)", default=30,
        help="Our promise to shops: days after their goods pass inspection. For micro and small "
             "enterprises the legal limit (45 with signed terms, 15 without) applies if it is sooner.",
    )

    os_advance_percent = fields.Float(
        "Advance to shops (%)", default=30.0,
        help="Default share of a purchase order paid to the shop up front, so it can buy material.",
    )
