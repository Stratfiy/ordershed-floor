# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    _inherit = "res.users"

    floor_away_until = fields.Date(
        string="Away until",
        help="Until this date (included) your approvals also go to the person covering for you.",
    )
    floor_approval_delegate_id = fields.Many2one(
        "res.users",
        string="Covered by",
        help="Approves in your place while you are away or on leave.",
    )

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ["floor_away_until", "floor_approval_delegate_id"]

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + ["floor_away_until", "floor_approval_delegate_id"]

    @api.constrains("floor_approval_delegate_id")
    def _check_floor_delegate(self):
        for user in self:
            if user.floor_approval_delegate_id == user:
                raise ValidationError(self.env._("Choose somebody else to cover for you."))

    def _floor_is_away(self):
        """Away = account switched off, marked away, or on approved leave today."""
        self.ensure_one()
        user = self.sudo()
        if not user.active:
            return True
        today = fields.Date.context_today(self)
        if user.floor_away_until and user.floor_away_until >= today:
            return True
        # only when the leave app is installed
        if "hr.employee" in self.env and "is_absent" in self.env["hr.employee"]._fields:
            return any(user.employee_ids.mapped("is_absent"))
        return False

    def _floor_cover(self):
        """The person covering for this user, if that person is here."""
        self.ensure_one()
        delegate = self.sudo().floor_approval_delegate_id
        if delegate and delegate != self and not delegate._floor_is_away():
            return delegate
        return self.env["res.users"]
