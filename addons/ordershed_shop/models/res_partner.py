from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_terms_approved = fields.Boolean(
        string="Pay on terms approved",
        help="The buyer may choose 'Pay in 30 days' at checkout, within the credit limit.",
        tracking=True,
    )
    os_credit_available = fields.Monetary(
        string="Credit available",
        compute="_compute_os_credit_available",
        help="Credit limit minus unpaid invoices minus confirmed orders not yet invoiced.",
    )

    @api.depends("credit_limit", "credit", "credit_to_invoice", "os_terms_approved")
    def _compute_os_credit_available(self):
        for partner in self:
            commercial = partner.commercial_partner_id
            if not commercial.os_terms_approved or not commercial.credit_limit:
                partner.os_credit_available = 0.0
                continue
            used = commercial.credit + commercial.credit_to_invoice
            partner.os_credit_available = max(commercial.credit_limit - used, 0.0)

    def _os_can_pay_on_terms(self, amount):
        """Whether this buyer may pay `amount` on terms instead of paying now."""
        self.ensure_one()
        commercial = self.sudo().commercial_partner_id
        if not commercial.os_terms_approved or not commercial.credit_limit:
            return False
        currency = commercial.currency_id or self.env.company.currency_id
        return currency.compare_amounts(amount, commercial.os_credit_available) <= 0

    def action_os_approve_terms(self):
        """Approve 30-day terms: the buyer's orders and invoices then fall due 30 days later."""
        term = self.env.ref("account.account_payment_term_30days", raise_if_not_found=False)
        for partner in self.commercial_partner_id:
            vals = {"os_terms_approved": True}
            if term:
                vals["property_payment_term_id"] = term.id
            partner.write(vals)
        return True

    def action_os_stop_terms(self):
        self.commercial_partner_id.write({"os_terms_approved": False})
        return True

    def os_is_supplier_only(self):
        """A supplier company that has never bought from us: no buyer pages for them."""
        self.ensure_one()
        return bool(self._fields.get("os_supplier_type") and self.os_supplier_type and not self.customer_rank)
