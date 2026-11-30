# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"
    _description = "Employee"

    slip_ids = fields.One2many(
        "hr.payslip", "employee_id", string="Payslips", readonly=True
    )
    payslip_count = fields.Integer(
        compute="_compute_payslip_count",
        groups="payroll.group_payroll_user",
    )

    def _compute_payslip_count(self):
        for employee in self:
            employee.payslip_count = len(employee.slip_ids)

    def list_leaves(self, from_datetime, to_datetime, calendar=None, domain=None):
        """Odoo 20 port: resource.mixin.list_leaves() was removed from core.

        Same behaviour as Odoo 19: a list of (day, hours, resource.calendar.leaves)
        for each leave that overlaps working time in the period.
        """
        from datetime import timezone as dt_timezone

        resource = self.resource_id
        calendar = calendar or self.resource_calendar_id
        if not from_datetime.tzinfo:
            from_datetime = from_datetime.replace(tzinfo=dt_timezone.utc)
        if not to_datetime.tzinfo:
            to_datetime = to_datetime.replace(tzinfo=dt_timezone.utc)
        resources_per_tz = resource._get_resources_per_tz()
        attendances = calendar._attendance_intervals_batch(
            from_datetime, to_datetime, resources_per_tz
        )[resource.id]
        leaves = calendar._leave_intervals_batch(
            from_datetime, to_datetime, resources_per_tz, domain
        )[resource.id]
        return [
            (start.date(), (stop - start).total_seconds() / 3600, leave)
            for start, stop, leave in (leaves & attendances)
        ]
