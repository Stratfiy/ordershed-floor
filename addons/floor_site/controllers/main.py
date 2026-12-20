# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What the company's public website talks to.

Three addresses, no login, nothing readable except the open job list:

    POST /site/v1/lead    a quote request or a shop application  -> an enquiry (crm.lead)
    GET  /site/v1/jobs    job positions that are hiring (target above zero)
    POST /site/v1/apply   a job application with a CV            -> an applicant (hr.applicant)
    GET  /site/v1/slots   free half-hour call slots for the next two weeks
    POST /site/v1/book    books one slot -> a calendar meeting for the host and an enquiry

The website posts ordinary form data. Each answer is JSON: {"ok": true} or
{"ok": false, "error": "..."}. The person who filled in the form gets one
acknowledgement email, from the templates in data/mail_templates.xml.
"""

import json
import logging
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from markupsafe import Markup, escape

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

# kind of form -> the tag its enquiry is filed under
LEAD_TAGS = {
    "quote": "Website RFQ",
    "floor": "OS.Floor",
    "portal": "Buyer portal",
    "launch": "Launch list",
    "guide": "Guide reader",
}
LEAD_TITLES = {
    "quote": "Quote request",
    "floor": "OS.Floor application",
    "portal": "Buyer portal access request",
    "launch": "Early access request",
    "guide": "Asked for new guides",
}
# extra questions a form may send; shown in the enquiry's notes under these labels
LEAD_EXTRAS = (
    ("process", "Process"),
    ("material", "Material"),
    ("quantity", "Quantity"),
    ("needed_by", "Needed by"),
    ("city", "City"),
    ("processes", "Processes"),
    ("machines", "Machines"),
    ("certifications", "Certifications"),
    ("page", "Sent from page"),
)
# Call booking: half-hour slots, Monday to Saturday, 10:00 to 18:00 India time, from tomorrow.
IST = timezone(timedelta(hours=5, minutes=30))
SLOT = timedelta(minutes=30)
DAY_START, DAY_END = 10, 18
BOOK_DAYS = 14
BOOK_TITLES = {"call": "Call", "demo": "Floor demo"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_FILE = 4 * 1024 * 1024
DRAWING_TYPES = ("pdf", "step", "stp", "iges", "igs", "dxf", "dwg", "zip", "png", "jpg", "jpeg")
CV_TYPES = ("pdf", "doc", "docx")
PER_HOUR = 30
_hits = defaultdict(deque)  # per worker process; a brake on floods, not an exact count


def _reply(payload, status=200, cache=None):
    headers = [("Content-Type", "application/json"), ("Cache-Control", cache or "no-store")]
    return request.make_response(json.dumps(payload), headers=headers, status=status)


def _fail(message, status=400):
    return _reply({"ok": False, "error": message}, status)


def _too_many():
    ip = request.httprequest.remote_addr or "?"
    now = time.time()
    hits = _hits[ip]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= PER_HOUR:
        return True
    hits.append(now)
    return False


def _text(name, limit=200):
    return (request.params.get(name) or "").strip()[:limit]


def _upload(name, allowed):
    """The uploaded file as (filename, bytes), None when there is none, or an error string."""
    f = request.httprequest.files.get(name)
    if not f or not f.filename:
        return None
    ext = f.filename.rsplit(".", 1)[-1].lower() if "." in f.filename else ""
    if ext not in allowed:
        return "That file type is not accepted. Use one of: %s." % ", ".join(allowed)
    data = f.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        return "The file is larger than 4 MB. Please send a smaller one."
    return (f.filename[:120], data)


def _attach(record, upload):
    request.env["ir.attachment"].sudo().create({
        "name": upload[0], "raw": upload[1], "res_model": record._name, "res_id": record.id,
    })


def _acknowledge(record, template):
    """Send the acknowledgement. A mail problem must never lose the form that was just saved."""
    tmpl = request.env.ref("floor_site." + template, raise_if_not_found=False)
    if not tmpl or not record.email_from:
        return
    try:
        tmpl.sudo().send_mail(record.id, force_send=True)
        record.message_post(body="Acknowledgement email sent to %s." % record.email_from)
    except Exception:
        _logger.exception("Could not send %s for %s %s", template, record._name, record.id)


def _booking_host():
    """Whose calendar is booked: the login in floor_site.booking_host, else the first administrator."""
    env = request.env
    login = env["ir.config_parameter"].sudo().get_str("floor_site.booking_host")
    user = env["res.users"].sudo().search([("login", "=", login)], limit=1) if login else env["res.users"]
    return user or env.ref("base.user_admin").sudo()


def _free_slots(host):
    """Start times (aware, UTC) of every free slot in the booking window."""
    now = datetime.now(timezone.utc)
    first_day = (now.astimezone(IST) + timedelta(days=1)).date()
    slots = []
    for offset in range(BOOK_DAYS):
        day = first_day + timedelta(days=offset)
        if day.weekday() == 6:  # Sunday
            continue
        start = datetime(day.year, day.month, day.day, DAY_START, tzinfo=IST)
        end = datetime(day.year, day.month, day.day, DAY_END, tzinfo=IST)
        while start + SLOT <= end:
            slots.append(start.astimezone(timezone.utc))
            start += SLOT
    if not slots:
        return []
    naive = lambda d: d.replace(tzinfo=None)  # Odoo stores naive UTC
    busy = request.env["calendar.event"].sudo().search([
        ("partner_ids", "in", host.partner_id.ids),
        ("start", "<", naive(slots[-1] + SLOT)),
        ("stop", ">", naive(slots[0])),
    ])
    taken = [(e.start, e.stop) for e in busy]
    return [s for s in slots if not any(b0 < naive(s + SLOT) and b1 > naive(s) for b0, b1 in taken)]


class FloorSite(http.Controller):
    @http.route("/site/v1/lead", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def lead(self, **kw):
        if _text("website"):  # a field people never see; only robots fill it
            return _reply({"ok": True})
        if _too_many():
            return _fail("Too many requests. Please try again in a while.", 429)
        kind = _text("kind", 20) or "quote"
        if kind not in LEAD_TAGS:
            return _fail("Unknown form.")
        name, company = _text("name"), _text("company")
        email, phone = _text("email"), _text("phone", 40)
        details = _text("details", 5000)
        if not name or not (email or phone):
            return _fail("Please give your name and an email address or phone number.")
        if email and not EMAIL_RE.match(email):
            return _fail("That email address does not look right.")
        drawing = _upload("drawing", DRAWING_TYPES)
        if isinstance(drawing, str):
            return _fail(drawing)

        env = request.env
        Tag = env["crm.tag"].sudo()
        tag = Tag.search([("name", "=", LEAD_TAGS[kind])], limit=1) or Tag.create({"name": LEAD_TAGS[kind]})
        rows = [(label, _text(key, 300)) for key, label in LEAD_EXTRAS]
        notes = Markup("").join(Markup("<p><b>%s:</b> %s</p>") % (label, value) for label, value in rows if value)
        if details:
            notes += Markup("<p>%s</p>") % Markup("<br>").join(escape(line) for line in details.splitlines())
        lead = env["crm.lead"].sudo().create({
            "name": "%s: %s" % (LEAD_TITLES[kind], company or name),
            "type": "opportunity",
            "contact_name": name,
            "partner_name": company or False,
            "email_from": email or False,
            "phone": phone or False,
            "description": notes,
            "tag_ids": [(6, 0, tag.ids)],
            "user_id": False,
        })
        if drawing:
            _attach(lead, drawing)
        _acknowledge(lead, "mail_lead_received")
        _logger.info("Website %s form -> enquiry %s", kind, lead.id)
        return _reply({"ok": True})

    @http.route("/site/v1/jobs", type="http", auth="public", methods=["GET"], csrf=False, save_session=False, readonly=True)
    def jobs(self, **kw):
        jobs = request.env["hr.job"].sudo().search([("no_of_recruitment", ">", 0)], order="sequence, name")
        return _reply({"ok": True, "jobs": [{
            "id": job.id,
            "name": job.name,
            "department": job.department_id.name or "",
            "openings": job.no_of_recruitment,
            "description": str(job.description or ""),
        } for job in jobs]}, cache="public, max-age=120")

    @http.route("/site/v1/apply", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def apply(self, **kw):
        if _text("website"):
            return _reply({"ok": True})
        if _too_many():
            return _fail("Too many requests. Please try again in a while.", 429)
        name, email, phone = _text("name"), _text("email"), _text("phone", 40)
        if not name or not email or not EMAIL_RE.match(email):
            return _fail("Please give your name and a valid email address.")
        try:
            job_id = int(_text("job_id", 12))
        except ValueError:
            return _fail("Please choose a role.")
        job = request.env["hr.job"].sudo().search([("id", "=", job_id), ("no_of_recruitment", ">", 0)], limit=1)
        if not job:
            return _fail("That role is no longer open.")
        cv = _upload("cv", CV_TYPES)
        if isinstance(cv, str):
            return _fail(cv)
        if not cv:
            return _fail("Please attach your CV as a PDF or Word file.")
        Applicant = request.env["hr.applicant"].sudo()
        if Applicant.search_count([("job_id", "=", job.id), ("email_from", "=ilike", email)]):
            return _reply({"ok": True, "already": True})
        linkedin, note = _text("linkedin", 300), _text("note", 3000)
        values = {"partner_name": name, "email_from": email, "partner_phone": phone or False, "job_id": job.id}
        if linkedin and "linkedin_profile" in Applicant._fields:
            values["linkedin_profile"] = linkedin
        if note and "applicant_notes" in Applicant._fields:
            values["applicant_notes"] = Markup("<p>%s</p>") % Markup("<br>").join(escape(line) for line in note.splitlines())
        # mail_notrack: Odoo's own stage email is not sent; ours below is the one acknowledgement
        applicant = Applicant.with_context(mail_notrack=True, mail_create_nosubscribe=True).create(values)
        _attach(applicant, cv)
        _acknowledge(applicant, "mail_applicant_received")
        _logger.info("Website application -> applicant %s for job %s", applicant.id, job.id)
        return _reply({"ok": True})

    @http.route("/site/v1/slots", type="http", auth="public", methods=["GET"], csrf=False, save_session=False, readonly=True)
    def slots(self, **kw):
        free = _free_slots(_booking_host())
        return _reply({"ok": True, "minutes": 30, "slots": [s.strftime("%Y-%m-%dT%H:%M:%SZ") for s in free]})

    @http.route("/site/v1/book", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def book(self, **kw):
        if _text("website"):
            return _reply({"ok": True})
        if _too_many():
            return _fail("Too many requests. Please try again in a while.", 429)
        name, company = _text("name"), _text("company")
        email, phone = _text("email"), _text("phone", 40)
        kind = _text("kind", 20) or "call"
        if kind not in BOOK_TITLES:
            return _fail("Unknown form.")
        if not name or not email or not EMAIL_RE.match(email):
            return _fail("Please give your name and a valid email address.")
        try:
            start = datetime.strptime(_text("start", 30), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            return _fail("Please choose a time.")
        host = _booking_host()
        if start not in _free_slots(host):
            return _fail("That time has just been taken. Please choose another.", 409)

        env = request.env
        Tag = env["crm.tag"].sudo()
        tag = Tag.search([("name", "=", "Call booking")], limit=1) or Tag.create({"name": "Call booking"})
        when = start.astimezone(IST).strftime("%a %d %b %Y, %H:%M India time")
        rows = [("Booked for", when), ("Sent from page", _text("page", 300))]
        notes = Markup("").join(Markup("<p><b>%s:</b> %s</p>") % row for row in rows if row[1])
        topic = _text("details", 2000)
        if topic:
            notes += Markup("<p>%s</p>") % Markup("<br>").join(escape(line) for line in topic.splitlines())
        title = "%s: %s" % (BOOK_TITLES[kind], company or name)
        lead = env["crm.lead"].sudo().create({
            "name": title, "type": "opportunity", "contact_name": name, "partner_name": company or False,
            "email_from": email, "phone": phone or False, "description": notes,
            "tag_ids": [(6, 0, tag.ids)], "user_id": host.id,
        })
        naive = start.replace(tzinfo=None)
        values = {
            "name": "%s with %s" % (title, name), "start": naive, "stop": naive + SLOT,
            "user_id": host.id, "partner_ids": [(6, 0, host.partner_id.ids)], "description": notes,
        }
        Event = env["calendar.event"].sudo()
        if "opportunity_id" in Event._fields:
            values["opportunity_id"] = lead.id
        # no_mail_to_attendees: Odoo's own invitation is not sent; ours below is the one confirmation
        event = Event.with_context(no_mail_to_attendees=True, mail_notrack=True, mail_create_nosubscribe=True).create(values)
        tmpl = env.ref("floor_site.mail_booking_confirmed", raise_if_not_found=False)
        if tmpl:
            try:
                tmpl.sudo().with_context(booking_when=when, booking_what=BOOK_TITLES[kind].lower()).send_mail(lead.id, force_send=True)
                lead.message_post(body="Booking confirmation sent to %s." % email)
            except Exception:
                _logger.exception("Could not send the booking confirmation for enquiry %s", lead.id)
        _logger.info("Website booking -> meeting %s, enquiry %s", event.id, lead.id)
        return _reply({"ok": True, "when": when})
