import base64

from odoo import http
from odoo.exceptions import UserError, ValidationError
from odoo.http import request

MAX_IMAGE = 5 * 1024 * 1024
MAX_CSV = 2 * 1024 * 1024
FIELDS = ("name", "part_number", "brand", "hsn", "description", "price", "moq", "lead_days", "stock_qty", "min_stock")


class SellerCatalogue(http.Controller):

    def _seller(self):
        partner = request.env.user.partner_id.commercial_partner_id
        return partner if (not request.env.user._is_public() and partner.sudo().os_is_seller) else None

    def _item(self, seller, item_id):
        item = request.env["os.seller.listing"].sudo().browse(int(item_id)).exists()
        return item if item and item.seller_id == seller else None

    def _back(self, msg, **extra):
        query = "&".join("%s=%s" % (k, v) for k, v in dict(msg=msg, **extra).items())
        return request.redirect("/my/catalogue?" + query)

    @http.route("/my/catalogue", type="http", auth="user", website=True)
    def catalogue(self, **kw):
        seller = self._seller()
        if not seller:
            return request.redirect("/my")
        items = request.env["os.seller.listing"].sudo().search([("seller_id", "=", seller.id)])
        return request.render("ordershed_seller.portal_catalogue", {
            "seller": seller, "items": items, "msg": kw.get("msg"), "count": kw.get("count"),
            "page_name": "catalogue", "markup": request.env.company.os_markup_percent,
        })

    @http.route(["/my/catalogue/new", "/my/catalogue/<int:item_id>"], type="http", auth="user", website=True)
    def item_form(self, item_id=None, **kw):
        seller = self._seller()
        if not seller:
            return request.redirect("/my")
        item = self._item(seller, item_id) if item_id else request.env["os.seller.listing"]
        if item_id and not item:
            return request.redirect("/my/catalogue")
        return request.render("ordershed_seller.portal_catalogue_item", {
            "seller": seller, "item": item, "error": kw.get("error"), "page_name": "catalogue",
        })

    @http.route("/my/catalogue/save", type="http", auth="user", methods=["POST"], website=True)
    def item_save(self, item_id=None, image=None, **post):
        seller = self._seller()
        if not seller:
            return request.redirect("/my")
        vals = {k: post.get(k) for k in FIELDS}
        if image and getattr(image, "filename", ""):
            data = image.read(MAX_IMAGE + 1)
            if len(data) <= MAX_IMAGE:
                vals["image"] = base64.b64encode(data)
        Listing = request.env["os.seller.listing"].sudo()
        try:
            if item_id:
                item = self._item(seller, item_id)
                if not item:
                    return request.redirect("/my/catalogue")
                item._seller_write(vals)
            else:
                item = Listing._seller_create(seller, vals)
        except (UserError, ValidationError, ValueError) as e:
            target = "/my/catalogue/%s" % item_id if item_id else "/my/catalogue/new"
            return request.redirect("%s?error=%s" % (target, "check"))
        return self._back("saved")

    @http.route("/my/catalogue/<int:item_id>/stock", type="http", auth="user", methods=["POST"], website=True)
    def item_stock(self, item_id, stock_qty=None, price=None, **kw):
        seller = self._seller()
        item = seller and self._item(seller, item_id)
        if not item:
            return request.redirect("/my")
        vals = {}
        if stock_qty not in (None, ""):
            vals["stock_qty"] = stock_qty
        if price not in (None, ""):
            vals["price"] = price
        try:
            item._seller_write(vals)
        except (UserError, ValidationError, ValueError):
            return self._back("bad_number")
        return self._back("stock")

    @http.route("/my/catalogue/<int:item_id>/<any(pause,resume):act>", type="http", auth="user",
                methods=["POST"], website=True)
    def item_toggle(self, item_id, act, **kw):
        seller = self._seller()
        item = seller and self._item(seller, item_id)
        if not item:
            return request.redirect("/my")
        if act == "pause" and item.state == "live":
            item.action_pause()
        elif act == "resume":
            item.action_resume()
        return self._back(act)

    @http.route("/my/catalogue/upload", type="http", auth="user", methods=["POST"], website=True)
    def upload(self, csv_file=None, **kw):
        seller = self._seller()
        if not seller:
            return request.redirect("/my")
        data = csv_file.read(MAX_CSV + 1) if csv_file else b""
        if not data or len(data) > MAX_CSV:
            return self._back("bad_file")
        try:
            result = request.env["os.seller.listing"].sudo()._seller_import_csv(seller, data)
        except UserError:
            return self._back("bad_file")
        request.session["os_import_errors"] = result["errors"]
        return self._back("imported", count="%s-%s-%s" % (result["created"], result["updated"], len(result["errors"])))

    @http.route("/my/catalogue/template.csv", type="http", auth="user")
    def template(self, **kw):
        body = request.env["os.seller.listing"].sudo()._csv_template()
        return request.make_response(body, headers=[
            ("Content-Type", "text/csv; charset=utf-8"),
            ("Content-Disposition", 'attachment; filename="ordershed-catalogue-template.csv"'),
        ])
