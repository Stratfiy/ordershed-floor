"""Buyers download their order documents from the portal.

Only buyer-safe documents are offered (no supplier names, costs or internal comparisons), and only those
that exist for this order. Access uses the same check as the order page itself.
"""
import re

from odoo import http
from odoo.exceptions import AccessError, MissingError
from odoo.http import request
from odoo.http.stream import content_disposition

from odoo.addons.portal.controllers.portal import CustomerPortal


class OrderDocumentsPortal(CustomerPortal):

    @http.route("/my/orders/<int:order_id>/documents/<string:kind>/<int:res_id>", type="http", auth="public", website=True)
    def os_order_document(self, order_id, kind, res_id, access_token=None, download=False, **kw):
        try:
            order = self._document_check_access("sale.order", order_id, access_token=access_token)
        except (AccessError, MissingError):
            return request.redirect("/my")
        doc = next((d for d in order.sudo().os_portal_documents() if d["kind"] == kind and d["res_id"] == res_id), None)
        if not doc:
            return request.not_found()
        Report = request.env["ir.actions.report"].sudo().with_company(order.company_id)
        pdf = Report._render_qweb_pdf(doc["report"], [res_id])[0]
        name = re.sub(r"[^\w\- ]+", "", "%s %s" % (doc["label"], doc["ref"])).strip().replace(" ", "_") + ".pdf"
        return request.make_response(pdf, headers=[
            ("Content-Type", "application/pdf"), ("Content-Length", len(pdf)),
            ("Content-Disposition", content_disposition(name, disposition_type="attachment" if download else "inline")),
        ])
