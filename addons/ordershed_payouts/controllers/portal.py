from odoo import fields, http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal

MAX_BYTES = 10 * 1024 * 1024
TYPES = (".pdf", ".jpg", ".jpeg", ".png")


class ShopInvoicePortal(CustomerPortal):

    @http.route(["/my/purchase/<int:order_id>/invoice"], type="http", auth="public", methods=["POST"], website=True)
    def os_upload_invoice(self, order_id, access_token=None, invoice_number=None, invoice_date=None,
                          invoice_total=None, invoice_file=None, **kw):
        try:
            order_sudo = self._document_check_access("purchase.order", order_id, access_token=access_token)
        except (AccessError, MissingError):
            return request.redirect("/my")
        back = order_sudo.get_portal_url()
        sep = "&" if "?" in back else "?"
        name = (getattr(invoice_file, "filename", "") or "").lower()
        content = invoice_file.read(MAX_BYTES + 1) if invoice_file else b""
        if not content or len(content) > MAX_BYTES or not name.endswith(TYPES):
            return request.redirect(back + sep + "invoice=bad_file")
        try:
            date = fields.Date.to_date(invoice_date) if invoice_date else None
            total = float(invoice_total) if invoice_total else 0.0
            order_sudo._os_bill_from_upload(invoice_number, date, total, invoice_file.filename, content)
        except (UserError, ValueError):
            return request.redirect(back + sep + "invoice=error")
        return request.redirect(back + sep + "invoice=sent")
