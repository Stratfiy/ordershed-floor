from odoo import fields, models

TRUST = [("new", "New"), ("verified", "Verified"), ("trusted", "Trusted")]
TRUST_RANK = {"new": 0, "verified": 1, "trusted": 2}


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_supplier_type = fields.Selection(
        [("distributor", "Distributor (sells from stock)"), ("manufacturer", "Manufacturer (makes to drawing)")],
        string="OrderShed supplier",
        help="Set when the supplier signs up on the website.",
    )
    os_trust = fields.Selection(
        TRUST, string="Trust level", default="new", tracking=True,
        help="New: sees starter jobs only. Verified: after our team has visited and checked certificates. "
             "Trusted: after good orders; sees every job.",
    )
    os_processes = fields.Char("What they make or sell")
    os_registration = fields.Char("Company registration number", help="For suppliers outside India, who have no GSTIN.")
    os_brands = fields.Char("Brands they hold", help="Brands the supplier makes or is authorised to sell.")
    os_category_ids = fields.Many2many(
        "product.category", "os_supplier_category_rel", "partner_id", "category_id", string="Categories they supply",
        help="Catalogue categories chosen at sign-up. Used to send them the right enquiries.",
    )
    os_wants_floor = fields.Boolean("Wants the full Floor", help="Asked to run their shop on Floor when signing up.")
    os_quote_ids = fields.One2many("os.supplier.quote", "supplier_id", "Quotes")

    def os_trust_rank(self):
        self.ensure_one()
        return TRUST_RANK.get(self.commercial_partner_id.os_trust or "new", 0)

    def action_os_verify(self):
        self.commercial_partner_id.write({"os_trust": "verified"})

    def action_os_trust(self):
        self.commercial_partner_id.write({"os_trust": "trusted"})
