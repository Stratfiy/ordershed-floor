# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Supplier sign-up: the email address is proven with a code before anything is created."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import email_normalize

MINUTES, TRIES, PER_EMAIL_HOUR, PER_IP_HOUR = 15, 5, 4, 20


class VendorSignup(models.Model):
    _name = "os.vendor.signup"
    _description = "Supplier sign-up waiting for its email code"
    _order = "id desc"

    token = fields.Char(default=lambda s: secrets.token_urlsafe(32), required=True, index=True, groups="base.group_system")
    email = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    company = fields.Char(required=True)
    phone = fields.Char(required=True)
    country_id = fields.Many2one("res.country")
    makes = fields.Boolean()
    sells = fields.Boolean()
    ip = fields.Char()
    code_hash = fields.Char(groups="base.group_system")
    until = fields.Datetime()
    tries = fields.Integer()
    sent = fields.Integer()
    done = fields.Boolean()

    def _hash(self, code):
        return hashlib.sha256(("%s:%s" % (self.token, code)).encode()).hexdigest()

    @api.model
    def _start(self, vals, ip):
        email = email_normalize(vals.get("email") or "")
        if not email:
            raise UserError("Please enter a valid work email. It is your login.")
        if self.env["res.users"].sudo().with_context(active_test=False).search_count([("login", "=ilike", email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"))], limit=1):
            raise UserError("This email already has a login. Please sign in instead.")
        hour = fields.Datetime.now() - timedelta(hours=1)
        if ip and self.sudo().search_count([("ip", "=", ip), ("create_date", ">", hour)]) >= PER_IP_HOUR:
            raise UserError("Too many sign-ups from here. Please try again in an hour.")
        signup = self.sudo().create(dict(vals, email=email, ip=ip))
        signup._send()
        return signup

    def _send(self):
        self.ensure_one()
        hour = fields.Datetime.now() - timedelta(hours=1)
        mine = self.sudo().search([("email", "=", self.email), ("write_date", ">", hour)])
        if sum(mine.mapped("sent")) >= PER_EMAIL_HOUR:
            raise UserError("Too many codes were sent to this email. Please try again in an hour.")
        code = "%06d" % secrets.randbelow(10 ** 6)
        self.write({"code_hash": self._hash(code), "until": fields.Datetime.now() + timedelta(minutes=MINUTES), "tries": 0, "sent": self.sent + 1})
        self.env["akbar.brain"]._mail(self.email, "%s is your OrderShed code" % code, (
            "<p>Hello,</p><p>Your code to join OrderShed as a supplier is <b style=\"font-size:20px;letter-spacing:3px\">%s</b>.</p>"
            "<p>It works for %d minutes. If you did not ask for it, ignore this email. We will never ask you for this code.</p>") % (code, MINUTES))

    def _check(self, code):
        """None when right, else what to tell the person."""
        self.ensure_one()
        if self.done or not self.code_hash or not self.until or self.until < fields.Datetime.now():
            return "That code has expired. Please ask for a new one."
        if self.tries >= TRIES:
            return "Too many tries. Please ask for a new code."
        self.tries += 1
        if not hmac.compare_digest(self.code_hash, self._hash("".join(c for c in str(code or "") if c.isdigit()))):
            return "That code is not right. Please check the email and try again."
        return None

    def _finish(self, password):
        """The email is proven: make the company, its person and the login."""
        self.ensure_one()
        env, Partner = self.env, self.env["res.partner"].sudo()
        company = Partner.create({
            "name": self.company, "is_company": True, "phone": self.phone, "email": self.email, "country_id": self.country_id.id,
            "os_supplier_type": "manufacturer" if self.makes else "distributor", "os_trust": "new", "os_is_seller": self.sells,
            "os_makes": self.makes})
        contact = Partner.create({"name": self.name, "parent_id": company.id, "email": self.email, "phone": self.phone, "type": "contact"})
        env["res.users"].sudo().with_context(no_reset_password=True, host_id=env["website"].search([], limit=1).id)._create_user_from_template({
            "name": self.name, "login": self.email, "email": self.email, "partner_id": contact.id, "password": password})
        company._os_check()
        self.write({"done": True, "code_hash": False})
        return company

    @api.autovacuum
    def _gc_old(self):
        self.sudo().search([("create_date", "<", fields.Datetime.now() - timedelta(days=7))]).unlink()
