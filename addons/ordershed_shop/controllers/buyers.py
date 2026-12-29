"""Buyer sign-up and "Send a requirement" on the portal.

Sign-up gives a working login at once, like the supplier side. A requirement (typed text plus
drawings or files) becomes a quote request in Floor: a draft quotation holding the buyer's own words
and files, with a to-do for the sales team. The team reads it (with AI if they like), prices it and
sends the quote back to the buyer's portal.
"""

import base64
import logging
import re

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.http.session import authenticate

_logger = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FILE_TYPES = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".dxf", ".dwg", ".step", ".stp", ".igs", ".iges",
              ".stl", ".x_t", ".sldprt", ".xlsx", ".xls", ".csv", ".docx", ".txt", ".zip")
MAX_FILES, MAX_BYTES = 10, 25 * 1024 * 1024


def _clip(value, n=160):
    return (value or "").strip()[:n]


def _buyer():
    """The signed-in user's buyer company, or None (suppliers and the public are not buyers)."""
    user = request.env.user
    if user._is_public():
        return None
    company = user.partner_id.commercial_partner_id.sudo()
    return None if company.os_is_supplier_only() else company


class BuyerPortal(http.Controller):

    @http.route("/buyers/join", type="http", auth="public", website=True, sitemap=True)
    def join(self, **kw):
        if not request.env.user._is_public():
            return request.redirect("/my/requests")
        return request.render("ordershed_shop.buyer_join_page", {"values": kw, "error": None, "countries": self._countries()})

    def _countries(self):
        return request.env["res.country"].sudo().search([])

    @http.route("/buyers/join/submit", type="http", auth="public", methods=["POST"], website=True)
    def join_submit(self, **post):
        def again(error):
            values = {k: v for k, v in post.items() if k not in ("password", "csrf_token")}
            return request.render("ordershed_shop.buyer_join_page", {"values": values, "error": error, "countries": self._countries()})

        if post.get("website_url"):  # hidden field only robots fill in
            return request.redirect("/")
        company_name, name = _clip(post.get("company"), 120), _clip(post.get("name"), 120)
        email, phone = _clip(post.get("email")).lower(), _clip(post.get("phone"), 30)
        city, gstin = _clip(post.get("city"), 80), _clip(post.get("gstin"), 15).upper()
        password = post.get("password") or ""
        Country = request.env["res.country"].sudo()
        country = Country.browse(int(post["country_id"])).exists() if (post.get("country_id") or "").isdigit() else Country
        country = country or request.env.ref("base.in")
        if not (company_name and name and phone):
            return again("Please fill in your company, your name and your phone.")
        if not EMAIL_RE.match(email):
            return again("Please enter a valid work email. It is your login.")
        if len(password) < 8:
            return again("Please choose a password of at least 8 characters.")
        if gstin and not re.match(r"^[0-9A-Z]{15}$", gstin):
            return again("A GSTIN has 15 letters and numbers. Leave it blank if you don't have it to hand.")
        Users = request.env["res.users"].sudo()
        if Users.with_context(active_test=False).search_count([("login", "=ilike", email)], limit=1):
            return again("This email already has a login. Please sign in instead.")

        Partner = request.env["res.partner"].sudo()
        company = Partner.create({
            "name": company_name, "is_company": True, "city": city, "phone": phone, "email": email,
            "vat": gstin or False, "country_id": country.id, "customer_rank": 1,
        })
        contact = Partner.create({"name": name, "parent_id": company.id, "email": email, "phone": phone,
                                  "type": "contact", "customer_rank": 1})
        try:
            Users.with_context(no_reset_password=True)._create_user_from_template({
                "name": name, "login": email, "email": email, "partner_id": contact.id, "password": password,
            })
        except (UserError, ValueError) as err:
            _logger.warning("Buyer sign-up failed for %s: %s", email, err)
            request.env.cr.rollback()
            return again("We couldn't create your login. Please call us and we'll set it up.")

        Tag = request.env["crm.tag"].sudo()
        tag = Tag.search([("name", "=", "Buyer sign-up")], limit=1) or Tag.create({"name": "Buyer sign-up"})
        request.env["crm.lead"].sudo().create({
            "name": "Buyer sign-up: %s" % company.name, "type": "opportunity", "partner_id": company.id,
            "contact_name": name, "partner_name": company.name, "email_from": email, "phone": phone,
            "description": "%s, %s. GSTIN: %s. Phone %s." % (city or "city not given", country.name, gstin or "not given", phone),
            "tag_ids": [(6, 0, tag.ids)],
        })
        request.env.cr.commit()
        authenticate(request.session, request.env, {"login": email, "password": password, "type": "password"})
        return request.redirect("/my/requests?welcome=1")

    # ---- requirements ---------------------------------------------------

    def _my_requests(self, company):
        return request.env["sale.order"].sudo().search(
            [("partner_id", "child_of", company.id), ("os_from_portal", "=", True)], order="id desc", limit=50)

    @http.route("/my/requests", type="http", auth="user", website=True)
    def requests(self, **kw):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        orders, find = self._my_requests(company), _clip(kw.get("find"), 60)
        if find:
            orders = orders.filtered(lambda o: find.lower() in " ".join(filter(None, [o.name, o.client_order_ref, *o.order_line.mapped("name")])).lower())
        # the new look is in the ordershed_app add-on and has its own switch; without it this page works on its own
        app = hasattr(request.env.user, "_os_app") and request.env.user._os_app()
        return request.render("ordershed_shop.buyer_requests_app" if app else "ordershed_shop.buyer_requests", {
            "company": company, "orders": orders, "find": find, "new": kw.get("new"), "welcome": kw.get("welcome"),
            "sent": kw.get("sent"), "error": kw.get("error"), "page_name": "requests"})

    @http.route("/my/requests/send", type="http", auth="user", methods=["POST"], website=True)
    def send(self, **post):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        text = _clip(post.get("details"), 8000)
        files = [f for f in request.httprequest.files.getlist("files") if f and f.filename]
        if not text and not files:
            return request.redirect("/my/requests?error=empty")
        if len(files) > MAX_FILES:
            return request.redirect("/my/requests?error=many")
        blobs = []
        for f in files:
            name = f.filename.rsplit("/", 1)[-1][:120]
            if not name.lower().endswith(FILE_TYPES):
                return request.redirect("/my/requests?error=type")
            data = f.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                return request.redirect("/my/requests?error=big")
            blobs.append((name, data))
        user = request.env.user
        needed = post.get("needed_by")
        try:
            needed = fields.Date.to_date(needed) if needed else False
        except ValueError:
            needed = False
        SO = request.env["sale.order"].sudo()
        vals = {
            "partner_id": user.partner_id.id,
            "client_order_ref": _clip(post.get("ref"), 60) or False,
            "commitment_date": needed or False,
            "os_from_portal": True,
        }
        if "os_requirement" in SO._fields:  # the documents add-on keeps the buyer's own words here
            vals["os_requirement"] = text or "(see attached files)"
        so = SO.create(vals)
        if text and "os_requirement" not in SO._fields:
            so.message_post(body=text, message_type="comment", subtype_xmlid="mail.mt_note")
        atts = request.env["ir.attachment"].sudo().create([{
            "name": n, "raw": d, "res_model": "sale.order", "res_id": so.id} for n, d in blobs])
        so.message_post(
            body="New requirement from %s (%s) on the portal.%s" % (
                company.name, user.name, (" Files: %s." % ", ".join(n for n, _ in blobs)) if blobs else ""),
            attachment_ids=atts.ids, message_type="comment", subtype_xmlid="mail.mt_note")
        assignee = so.user_id or request.env.ref("base.user_admin")
        so.activity_schedule("mail.mail_activity_data_todo", user_id=assignee.id,
                             summary="Quote this requirement", note="Read it (AI can help), price it, send the quote.")
        return request.redirect("/my/requests?sent=%s" % so.id)
