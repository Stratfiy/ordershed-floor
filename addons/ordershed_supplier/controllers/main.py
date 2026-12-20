"""Supplier sign-up, the public job board, and quoting on the portal.

Sign-up gives a working login at once (like selling on Amazon Business). Distributors land on
their catalogue; manufacturers land on the job board. Everyone starts at trust level New, and the
team gets a CRM lead to visit and verify them. A manufacturer can also ask for the full Floor.
"""

import base64
import logging
import re

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from odoo.http.session import authenticate

_logger = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TYPES = ("distributor", "manufacturer")


def _clip(value, n=160):
    return (value or "").strip()[:n]


def _supplier():
    """The signed-in user's supplier company, or None."""
    user = request.env.user
    if user._is_public():
        return None
    company = user.partner_id.commercial_partner_id.sudo()
    return company if company.os_supplier_type else None


def _lead(name, company, contact, tag_name, details):
    env = request.env
    Tag = env["crm.tag"].sudo()
    tag = Tag.search([("name", "=", tag_name)], limit=1) or Tag.create({"name": tag_name})
    return env["crm.lead"].sudo().create({
        "name": "%s: %s" % (name, company.name),
        "type": "opportunity",
        "partner_id": company.id,
        "contact_name": contact.name,
        "partner_name": company.name,
        "email_from": contact.email,
        "phone": contact.phone,
        "description": details,
        "tag_ids": [(6, 0, tag.ids)],
    })


class SupplierPortal(http.Controller):

    # ---- sign-up --------------------------------------------------------

    @http.route("/suppliers/join", type="http", auth="public", website=True, sitemap=True)
    def join(self, **kw):
        if _supplier():
            return request.redirect("/my/supplier")
        kind = kw.get("type") if kw.get("type") in TYPES else ""
        return request.render("ordershed_supplier.join_page", {"kind": kind, "values": kw, "error": None})

    @http.route("/suppliers/join/submit", type="http", auth="public", methods=["POST"], website=True)
    def join_submit(self, **post):
        def again(error):
            values = {k: v for k, v in post.items() if k not in ("password", "csrf_token")}
            return request.render("ordershed_supplier.join_page",
                                  {"kind": post.get("type"), "values": values, "error": error})

        if post.get("website_url"):  # hidden field only robots fill in
            return request.redirect("/")
        kind = post.get("type")
        company_name, name = _clip(post.get("company"), 120), _clip(post.get("name"), 120)
        email, phone = _clip(post.get("email")).lower(), _clip(post.get("phone"), 30)
        city, gstin = _clip(post.get("city"), 80), _clip(post.get("gstin"), 15).upper()
        what = _clip(post.get("what"), 300)
        password = post.get("password") or ""
        if kind not in TYPES:
            return again("Please choose what you do: sell from stock, or make to drawing.")
        if not (company_name and name and phone):
            return again("Please fill in your company, your name and your phone.")
        if not EMAIL_RE.match(email):
            return again("Please enter a valid email. It is your login.")
        if len(password) < 8:
            return again("Please choose a password of at least 8 characters.")
        if gstin and not re.match(r"^[0-9A-Z]{15}$", gstin):
            return again("A GSTIN has 15 letters and numbers. Leave it blank if you don't have it to hand.")
        Users = request.env["res.users"].sudo()
        if Users.with_context(active_test=False).search_count([("login", "=ilike", email)], limit=1):
            return again("This email already has a login. Please sign in instead.")

        Partner = request.env["res.partner"].sudo()
        india = request.env.ref("base.in", raise_if_not_found=False)
        company = Partner.create({
            "name": company_name, "is_company": True, "city": city, "phone": phone, "email": email,
            "vat": gstin or False, "country_id": india.id if india else False,
            "os_supplier_type": kind, "os_trust": "new", "os_is_seller": True,
            "os_processes": what, "os_wants_floor": kind == "manufacturer" and bool(post.get("floor")),
        })
        contact = Partner.create({"name": name, "parent_id": company.id, "email": email, "phone": phone, "type": "contact"})
        try:
            Users.with_context(no_reset_password=True)._create_user_from_template({
                "name": name, "login": email, "email": email, "partner_id": contact.id, "password": password,
            })
        except (UserError, ValueError) as err:
            _logger.warning("Supplier sign-up failed for %s: %s", email, err)
            request.env.cr.rollback()
            return again("We couldn't create your login. Please call us and we'll set it up.")

        details = "%s, %s. %s. GSTIN: %s. Phone %s." % (
            dict(company._fields["os_supplier_type"].selection)[kind], city or "city not given",
            what or "No description", gstin or "not given", phone)
        _lead("Supplier sign-up", company, contact, "Supplier sign-up", details + " Visit to verify, then set trust to Verified.")
        if company.os_wants_floor:
            _lead("Floor interest", company, contact, "Floor interest", "Supplier asked about Floor (optional) for their own shop. " + details)
        request.env.cr.commit()
        authenticate(request.session, request.env, {"login": email, "password": password, "type": "password"})
        return request.redirect("/my/supplier?welcome=1")

    # ---- supplier home ---------------------------------------------------

    @http.route("/my/supplier", type="http", auth="user", website=True)
    def home(self, **kw):
        company = _supplier()
        if not company:
            return request.redirect("/suppliers/join")
        jobs = request.env["os.supplier.job"].jobs_for(company)
        quotes = request.env["os.supplier.quote"].sudo().search([("supplier_id", "=", company.id)], limit=10, order="id desc")
        return request.render("ordershed_supplier.supplier_home", {
            "company": company, "jobs": jobs, "quotes": quotes, "welcome": kw.get("welcome"),
            "listings": len(company.os_listing_ids), "page_name": "supplier",
        })

    # ---- jobs --------------------------------------------------------------

    @http.route("/jobs-for-suppliers", type="http", auth="public", website=True, sitemap=True)
    def board(self, **kw):
        """Public board: anyone can see what work there is before signing up. No drawings, no buyers."""
        jobs = request.env["os.supplier.job"].sudo().search([("state", "=", "open")], limit=50)
        return request.render("ordershed_supplier.public_board", {"jobs": jobs, "company": _supplier()})

    @http.route("/my/jobs", type="http", auth="user", website=True)
    def my_jobs(self, **kw):
        company = _supplier()
        if not company:
            return request.redirect("/suppliers/join")
        jobs = request.env["os.supplier.job"].jobs_for(company)
        mine = {q.job_id.id: q for q in company.os_quote_ids}
        return request.render("ordershed_supplier.portal_jobs",
                              {"company": company, "jobs": jobs, "mine": mine, "page_name": "jobs"})

    def _job(self, company, job_id, quoting=False):
        job = request.env["os.supplier.job"].sudo().browse(int(job_id)).exists()
        if not job:
            return None
        allowed = job.visible_to(company) if quoting else job.viewable_by(company)
        return job if allowed else None

    @http.route("/my/jobs/<int:job_id>", type="http", auth="user", website=True)
    def job(self, job_id, **kw):
        company = _supplier()
        job = company and self._job(company, job_id)
        if not job:
            return request.redirect("/my/jobs")
        quote = company.os_quote_ids.filtered(lambda q: q.job_id == job)[:1]
        return request.render("ordershed_supplier.portal_job", {
            "company": company, "job": job, "quote": quote, "msg": kw.get("msg"), "page_name": "jobs",
            "queries": job.queries_for(company)})

    @http.route("/my/jobs/<int:job_id>/ask", type="http", auth="user", methods=["POST"], website=True)
    def ask(self, job_id, **post):
        company = _supplier()
        job = company and self._job(company, job_id)
        if not job or job.state != "open":
            return request.redirect("/my/jobs")
        job.ask(company, request.env.user, _clip(post.get("question"), 2000))
        return request.redirect("/my/jobs/%s?msg=asked#os_questions" % job.id)

    @http.route("/my/jobs/<int:job_id>/drawing", type="http", auth="user")
    def drawing(self, job_id, **kw):
        company = _supplier()
        job = company and self._job(company, job_id)
        if not job or not job.drawing:
            return request.not_found()
        data = base64.b64decode(job.drawing)
        name = job.drawing_name or "%s-drawing" % job.name
        return request.make_response(data, [
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", http.content_disposition(name)),
        ])

    @http.route("/my/jobs/<int:job_id>/quote", type="http", auth="user", methods=["POST"], website=True)
    def quote(self, job_id, **post):
        company = _supplier()
        job = company and self._job(company, job_id, quoting=True)
        if not job:
            return request.redirect("/my/jobs")
        try:
            price = float(post.get("unit_price") or 0)
            days = int(float(post.get("lead_days") or 0))
        except ValueError:
            price = days = 0
        if price <= 0 or days <= 0:
            return request.redirect("/my/jobs/%s?msg=bad" % job.id)
        Quote = request.env["os.supplier.quote"].sudo()
        quote = Quote.search([("job_id", "=", job.id), ("supplier_id", "=", company.id)], limit=1)
        vals = {"unit_price": price, "lead_days": days, "note": _clip(post.get("note"), 1000)}
        if quote:
            if quote.state != "sent":
                return request.redirect("/my/jobs/%s" % job.id)
            quote.write(vals)
        else:
            Quote.create(dict(vals, job_id=job.id, supplier_id=company.id))
            if not job.is_sample:
                job.message_post(body="New quote from %s: %s per unit, %s days." % (company.name, price, days))
        return request.redirect("/my/jobs/%s?msg=sent" % job.id)
