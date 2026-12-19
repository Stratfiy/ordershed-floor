from odoo import api, models

from odoo.addons.payment import utils as payment_utils


class PaymentProvider(models.Model):
    _inherit = "payment.provider"

    @api.model
    def _find_available_providers(self, company_id, partner_id, amount, *args, report=None, **kwargs):
        """Offer 'Pay on invoice' (shown as 'Pay in 30 days') only to approved buyers within their
        available credit. Everyone else pays now."""
        providers = super()._find_available_providers(
            company_id, partner_id, amount, *args, report=report, **kwargs
        )
        on_terms = providers.filtered(lambda p: p.custom_mode == "pay_on_invoice")
        if not on_terms:
            return providers
        partner = self.env["res.partner"].sudo().browse(partner_id).exists()
        if partner and partner._os_can_pay_on_terms(amount):
            return providers
        payment_utils.add_to_report(
            report, on_terms, available=False,
            reason=self.env._("Pay on terms is not approved for this buyer, or the order is over the credit available"),
        )
        return providers - on_terms
