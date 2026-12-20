from odoo import models


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def os_utr(self):
        """Bank reference for this payment: from the supplier payout line, else the memo."""
        self.ensure_one()
        line = self.env["os.payout.line"].sudo().search([("payment_id", "=", self.id)], limit=1)
        return line.utr or self.memo or ""

    def os_documents(self):
        """Invoices or bills this payment settled, for the receipt or remittance advice."""
        self.ensure_one()
        return self.reconciled_invoice_ids if self.payment_type == "inbound" else self.reconciled_bill_ids
