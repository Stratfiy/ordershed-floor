"""Seller sign-up from the company's public website (ordershed.com/sell/).

    POST /site/v1/seller   -> a supplier company, its contact and a "Supplier sign-up" enquiry

The website posts ordinary form data through its /api/floor/ rewrite and gets JSON back:
{"ok": true} or {"ok": false, "error": "..."}. No login is made here: sellers do not see
Floor yet. The team verifies the company, then invites it to the portal.
"""

import json
import logging
import re
import time
from collections import defaultdict, deque

from odoo import http
from odoo.http import request

from .main import EMAIL_RE, GROUPS, TYPES, _lead

_logger = logging.getLogger(__name__)
PER_HOUR = 20
_hits = defaultdict(deque)  # per worker process; a brake on floods, not an exact count


def _reply(payload, status=200):
    return request.make_response(json.dumps(payload), status=status, headers=[
        ("Content-Type", "application/json"), ("Cache-Control", "no-store")])


def _fail(message, status=400):
    return _reply({"ok": False, "error": message}, status)


def _too_many():
    ip = request.httprequest.remote_addr or "?"
    now, hits = time.time(), _hits[ip]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= PER_HOUR:
        return True
    hits.append(now)
    return False


def _text(name, limit=200):
    return (request.params.get(name) or "").strip()[:limit]


def _categories(sent):
    """The website sends ticked category names joined by ", "; one name has a comma in it."""
    Cat = request.env["product.category"].sudo()
    tops = Cat.search([("name", "in", GROUPS), ("parent_id", "=", False)])
    tokens = {t.strip().lower() for t in sent.split(",")}
    low = sent.lower()
    return Cat.search([("parent_id", "in", tops.ids)]).filtered(
        lambda c: c.name.lower() in tokens or ("," in c.name and c.name.lower() in low))


class SellerSite(http.Controller):

    @http.route("/site/v1/seller", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def seller(self, **kw):
        if _text("website"):  # a field people never see; only robots fill it
            return _reply({"ok": True})
        if _too_many():
            return _fail("Too many requests. Please try again in a while.", 429)
        env = request.env
        kind = _text("type", 20)
        company_name, name = _text("company", 120), _text("name", 120)
        email, phone = _text("email", 160).lower(), _text("phone", 30)
        city, country_text = _text("city", 80), _text("country", 80)
        number = _text("registration", 40)
        what, brands, site = _text("what", 300), _text("brands", 300), _text("site", 160)
        if kind not in TYPES:
            return _fail("Please choose what you do: sell from stock, or make parts.")
        if not (company_name and name):
            return _fail("Please fill in your company and your name.")
        if not EMAIL_RE.match(email):
            return _fail("Please enter a valid work email.")
        Country = env["res.country"].sudo()
        country = Country.search(["|", ("name", "=ilike", country_text), ("code", "=ilike", country_text)], limit=1) \
            if country_text else Country
        india = env.ref("base.in", raise_if_not_found=False)
        in_india = bool(india and country == india)
        gstin = number.upper() if in_india else ""
        if gstin and not re.match(r"^[0-9A-Z]{15}$", gstin):
            return _fail("A GSTIN has 15 letters and numbers. Leave it blank if you don't have it to hand.")
        Partner = env["res.partner"].sudo()
        if Partner.search_count([("email", "=ilike", email), ("os_supplier_type", "!=", False)], limit=1):
            return _reply({"ok": True, "already": True})
        categories = _categories(_text("categories", 1500))
        company = Partner.create({
            "name": company_name, "is_company": True, "city": city or False, "phone": phone or False, "email": email,
            "vat": gstin or False, "os_registration": False if in_india else (number or False),
            "country_id": country.id if country else False, "website": site or False,
            "os_supplier_type": kind, "os_trust": "new", "os_is_seller": True,
            "os_processes": what or False, "os_brands": brands or False,
            "os_category_ids": [(6, 0, categories.ids)],
        })
        contact = Partner.create({"name": name, "parent_id": company.id, "email": email, "phone": phone or False,
                                  "type": "contact"})
        details = "%s, %s, %s. %s. Categories: %s. Brands: %s. Tax or registration number: %s. Phone %s. Sent from %s." % (
            dict(company._fields["os_supplier_type"].selection)[kind], city or "city not given",
            country.name if country else (country_text or "country not given"), what or "No description",
            ", ".join(categories.mapped("name")) or "none chosen", brands or "not given",
            number or "not given", phone or "not given", _text("page", 120) or "the website")
        check = ("Visit to verify, then set trust to Verified." if in_india
                 else "Overseas: check company registration and brand authorisation by documents, then set trust to Verified.")
        _lead("Supplier sign-up", company, contact, "Supplier sign-up",
              details + " No login yet: invite to the portal after checking. " + check)
        _logger.info("Website seller sign-up -> partner %s", company.id)
        return _reply({"ok": True})
