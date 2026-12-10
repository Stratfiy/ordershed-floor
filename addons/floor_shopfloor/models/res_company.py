# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime, time, timedelta

from odoo import api, fields, models

COVER_TODO = "Operator absent today: arrange cover"


class ResCompany(models.Model):
    _inherit = "res.company"

    @api.model
    def _floor_absent_operators(self):
        """{employee: work orders waiting on a machine they run} for approved leave covering today."""
        today = fields.Date.context_today(self)
        start, end = datetime.combine(today, time.min), datetime.combine(today, time.max)
        leaves = self.env["hr.leave"].sudo().search([("state", "=", "validate"), ("date_from", "<=", end + timedelta(hours=6)), ("date_to", ">=", start - timedelta(hours=6))])
        found = {}
        for employee in leaves.mapped("employee_id"):
            centres = self.env["mrp.workcenter"].search([("floor_operator_ids", "in", employee.ids)])
            orders = self.env["mrp.workorder"].search([("workcenter_id", "in", centres.ids), ("state", "in", ("ready", "progress"))]) if centres else self.env["mrp.workorder"]
            if orders:
                found[employee] = orders
        return found

    @api.model
    def _floor_absence_cover(self):
        """Morning: a to-do on each manufacturing order that waits on an absent operator's machine."""
        admin = self.env.ref("base.user_admin")
        today = fields.Date.context_today(self)
        raised = 0
        for employee, orders in self._floor_absent_operators().items():
            for production in orders.mapped("production_id"):
                marker = "cover needed %s for %s" % (today, employee.name)
                if self.env["mail.message"].sudo().search_count([("model", "=", "mrp.production"), ("res_id", "=", production.id), ("body", "ilike", marker)]):
                    continue
                mine = orders.filtered(lambda w: w.production_id == production)
                production.message_post(body="Floor: %s. Waiting on %s." % (marker, ", ".join(mine.mapped("workcenter_id.name"))))
                owner = production.user_id if production.user_id and production.user_id.id > 1 else admin
                production.activity_schedule("mail.mail_activity_data_todo", summary=COVER_TODO, note="%s is on leave. Work orders: %s" % (employee.name, ", ".join(mine.mapped("name"))), user_id=owner.id, date_deadline=today)
                raised += 1
        return raised

    def _floor_extra_summary_rows(self):
        """Extra lines for the daily summary sent by floor_automations, when that add-on is installed."""
        self.ensure_one()
        rows = []
        co = [("company_id", "child_of", self.id)]
        certs = self.env["floor.certificate"].search(co + [("expires_on", "<=", fields.Date.context_today(self) + timedelta(days=30))])
        if certs:
            rows.append(("Certificates and calibrations expired or expiring within 30 days", len(certs), ", ".join(certs[:4].mapped("name"))))
        held = self.env["stock.lot"].search([("floor_on_hold", "=", True), ("company_id", "in", (self | self.child_ids).ids + [False])])
        if held:
            rows.append(("Lots on hold", len(held), ", ".join(held[:4].mapped("name"))))
        absent = self._floor_absent_operators()
        if absent:
            rows.append(("Operators absent with work waiting on their machines", len(absent), ", ".join(e.name for e in list(absent)[:4])))
        return rows
