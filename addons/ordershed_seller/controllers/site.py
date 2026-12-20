import json

from odoo import http
from odoo.http import request

LIMIT = 60


class CataloguePrices(http.Controller):
    """Live prices for ordershed.com's catalogue page (reached through the site's /api/floor/ rewrite).
    Only what is already public on the shop: published products, price before GST, stock, dispatch time."""

    @http.route("/site/v1/prices", type="http", auth="public", methods=["GET"], csrf=False,
                save_session=False, readonly=True)
    def prices(self, q=None, **kw):
        Product = request.env["product.template"].sudo()
        domain = [("sale_ok", "=", True), ("is_published", "=", True), ("list_price", ">", 0)]
        q = (q or "").strip()[:60]
        if q:
            domain += ["|", "|", ("name", "ilike", q), ("default_code", "ilike", q), ("l10n_in_hsn_code", "=ilike", q + "%")]
        products = Product.search(domain, order="name", limit=LIMIT)
        base = request.httprequest.host_url.rstrip("/")
        items = []
        for p in products:
            gst = sum(t.amount for t in p.taxes_id if t.amount_type == "percent")
            live = p.os_listing_ids.filtered(lambda i: i.state == "live")
            items.append({
                "name": p.name, "code": p.default_code or "", "hsn": p.l10n_in_hsn_code or "",
                "price": round(p.list_price, 2), "currency": p.currency_id.name, "gst": gst,
                "stock": p.os_seller_stock if live else None,
                "ships_in": p.os_seller_lead_days if live else None,
                "url": base + p.website_url,
            })
        body = json.dumps({"ok": True, "items": items, "more": len(items) == LIMIT})
        return request.make_response(body, headers=[
            ("Content-Type", "application/json"), ("Cache-Control", "public, max-age=120")])
