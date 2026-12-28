# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.ordershed_shop.controllers.buyers import _buyer


class Offers(http.Controller):

    def _orders(self, company, extra=()):
        jobs = request.env["os.supplier.job"].sudo().search([("os_shown", "=", True), ("sale_id.partner_id", "child_of", company.id)])
        return jobs.sale_id.filtered(lambda o: o.state in ("draft", "sent"))

    @http.route("/my/offers", type="http", auth="user", website=True)
    def offers(self, **kw):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        return request.render("ordershed_deals.offers_list", {"orders": self._orders(company), "page_name": "offers"})

    @http.route("/my/offers/<int:order_id>", type="http", auth="user", methods=["GET", "POST"], website=True)
    def compare(self, order_id, **post):
        company = _buyer()
        order = self._orders(company).filtered(lambda o: o.id == order_id) if company else None
        if not order:
            return request.redirect("/my/offers")
        said = error = None
        if request.httprequest.method == "POST":
            choices = {int(k[4:]): int(v) for k, v in post.items() if k.startswith("job_") and k[4:].isdigit() and v.isdigit()}
            try:
                with request.env.cr.savepoint():
                    said = order._os_choose(choices)
                if not said:
                    return request.redirect(order.get_portal_url())
            except UserError as exc:
                error = str(exc)
        jobs = order.os_job_ids.filtered(lambda j: j.os_shown and j.state == "open")
        return request.render("ordershed_deals.offers_page", {
            "order": order, "jobs": [(j, j._os_offers()) for j in jobs], "said": said, "error": error, "page_name": "offers",
            "money": order.currency_id.format})
