# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Join as a supplier: a short form, a code by email, a password, and straight in."""
import logging

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.http.session import authenticate

from odoo.addons.ordershed_supplier.controllers.main import SupplierPortal, _clip, _lead, _supplier

_logger = logging.getLogger(__name__)
KEY = "os_vendor_signup"


class Join(SupplierPortal):

    def _on(self):
        return request.env["res.users"]._os_vendor_on()

    def _pending(self):
        token = request.session.get(KEY)
        return request.env["os.vendor.signup"].sudo().search([("token", "=", token), ("done", "=", False)], limit=1) if token else None

    def _form(self, values=None, error=None):
        india = request.env.ref("base.in")
        return request.render("ordershed_vendor.join", {
            "values": values or {}, "error": error, "countries": request.env["res.country"].sudo().search([], order="name"), "india": india.id})

    @http.route()
    def join(self, **kw):
        if not self._on():
            return super().join(**kw)
        if _supplier():
            return request.redirect("/my/supplier")
        if not request.env.user._is_public():
            return request.redirect("/my")
        return self._form({"makes": kw.get("type") == "manufacturer", "sells": kw.get("type") == "distributor"})

    @http.route()
    def join_submit(self, **post):
        if not self._on():
            return super().join_submit(**post)
        if post.get("website_url"):  # hidden field only robots fill in
            return request.redirect("/")
        values = {"company": _clip(post.get("company"), 120), "name": _clip(post.get("name"), 120), "email": _clip(post.get("email")).lower(), "phone": _clip(post.get("phone"), 30),
                  "makes": bool(post.get("makes")), "sells": bool(post.get("sells")), "country_id": int(post["country_id"]) if (post.get("country_id") or "").isdigit() else 0}
        if not (values["company"] and values["name"] and values["phone"]):
            return self._form(values, "Please fill in your company, your name and your phone.")
        if not (values["makes"] or values["sells"]):
            return self._form(values, "Please tick what you do: make parts, sell from stock, or both.")
        country = request.env["res.country"].sudo().browse(values["country_id"]).exists() or request.env.ref("base.in")
        try:
            signup = request.env["os.vendor.signup"].sudo()._start(dict(values, country_id=country.id), request.httprequest.remote_addr)
        except UserError as exc:
            return self._form(values, str(exc))
        request.session[KEY] = signup.token
        return request.redirect("/suppliers/join/code")

    @http.route("/suppliers/join/code", type="http", auth="public", methods=["GET", "POST"], website=True, sitemap=False)
    def code(self, code=None, password=None, again=None, **kw):
        signup = self._pending() if self._on() else None
        if not signup:
            return request.redirect("/suppliers/join")
        error = said = None
        if request.httprequest.method == "POST":
            if again:
                try:
                    signup._send()
                    said = "We sent a new code."
                except UserError as exc:
                    error = str(exc)
            elif len(password or "") < 8:
                error = "Please choose a password of at least 8 characters."
            else:
                error = signup._check(code)
                if not error:
                    try:
                        with request.env.cr.savepoint():
                            company = signup._finish(password)
                    except Exception:
                        _logger.exception("Supplier sign-up could not be finished")
                        error = "We couldn't create your login. Please contact us and we'll set it up."
                    else:
                        _lead("Supplier sign-up", company, company.child_ids[:1], "Supplier sign-up", "%s%s. Email confirmed by code. Phone %s." % (
                            "Makes parts to drawing. " if signup.makes else "", "Sells from stock" if signup.sells else "", signup.phone))
                        request.session.pop(KEY, None)
                        request.env.cr.commit()
                        authenticate(request.session, request.env, {"login": signup.email, "password": password, "type": "password"})
                        return request.redirect("/my/supplier?welcome=1")
        return request.render("ordershed_vendor.join_code", {"email": signup.email, "error": error, "said": said})
