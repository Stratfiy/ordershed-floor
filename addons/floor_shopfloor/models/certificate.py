# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models

WARN_DAYS = 30
SOON = "Certificate expires within 30 days: renew it"
EXPIRED = "Certificate has expired"


class FloorCertificate(models.Model):
    _name = "floor.certificate"
    _description = "Certificate or calibration record"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "expires_on, id"

    name = fields.Char("Certificate", required=True, tracking=True)
    kind = fields.Selection([
        ("company", "Company certificate"), ("calibration", "Gauge or instrument calibration"),
        ("vendor", "Vendor certificate"), ("other", "Other"),
    ], required=True, default="company", tracking=True)
    number = fields.Char("Certificate number")
    issued_by = fields.Char("Issued by")
    partner_id = fields.Many2one("res.partner", "Vendor", help="For a vendor's certificate.")
    equipment_id = fields.Many2one("maintenance.equipment", "Gauge or machine", help="For a calibration.")
    issued_on = fields.Date()
    expires_on = fields.Date(required=True, tracking=True)
    user_id = fields.Many2one("res.users", "Responsible", default=lambda self: self.env.user, tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    document = fields.Binary("Scan", attachment=True)
    document_name = fields.Char()
    state = fields.Selection([("valid", "Valid"), ("soon", "Expiring soon"), ("expired", "Expired")], compute="_compute_state", search="_search_state")
    days_left = fields.Integer(compute="_compute_state")
    active = fields.Boolean(default=True)

    @api.depends("expires_on")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for rec in self:
            left = (rec.expires_on - today).days if rec.expires_on else 0
            rec.days_left = left
            rec.state = "expired" if left < 0 else "soon" if left <= WARN_DAYS else "valid"

    def _search_state(self, operator, value):
        today = fields.Date.context_today(self)
        limit = today + timedelta(days=WARN_DAYS)
        domains = {"expired": [("expires_on", "<", today)], "soon": [("expires_on", ">=", today), ("expires_on", "<=", limit)], "valid": [("expires_on", ">", limit)]}
        values = value if isinstance(value, (list, tuple)) else [value]
        wanted = [v for v in domains if (v in values) == (operator in ("=", "in"))]
        if not wanted:
            return [("id", "=", 0)]
        domain = domains[wanted[0]]
        for extra in wanted[1:]:
            domain = ["|"] + domain_and(domain) + domain_and(domains[extra])
        return domain

    @api.model
    def _floor_expiry_warnings(self):
        """Daily: one to-do when a certificate enters its last 30 days, one more when it expires."""
        today = fields.Date.context_today(self)
        admin = self.env.ref("base.user_admin")
        raised = 0
        for cert in self.search([("expires_on", "<=", today + timedelta(days=WARN_DAYS))]):
            summary = EXPIRED if cert.expires_on < today else SOON
            marker = "expired, warning raised" if cert.expires_on < today else "expiring, warning raised"
            seen = self.env["mail.message"].sudo().search_count([("model", "=", self._name), ("res_id", "=", cert.id), ("body", "ilike", marker)])
            if seen:
                continue
            cert.message_post(body="Floor: %s" % marker)
            owner = cert.user_id if cert.user_id and cert.user_id.id > 1 else admin
            cert.activity_schedule("mail.mail_activity_data_todo", summary=summary, user_id=owner.id, date_deadline=max(today, min(cert.expires_on, today + timedelta(days=7))))
            raised += 1
        return raised


def domain_and(domain):
    """A list of leaves joined by AND, written out in prefix form so it can sit under an OR."""
    return ["&"] * (len(domain) - 1) + domain
