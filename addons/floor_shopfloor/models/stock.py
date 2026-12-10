# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.exceptions import UserError


class StockLot(models.Model):
    _inherit = "stock.lot"

    floor_on_hold = fields.Boolean("On hold", copy=False, tracking=True, help="A lot on hold cannot be delivered to a customer.")
    floor_hold_reason = fields.Char("Hold reason", copy=False, tracking=True)

    def action_floor_hold(self, reason=None):
        for lot in self:
            lot.write({"floor_on_hold": True, "floor_hold_reason": reason or lot.floor_hold_reason or "Held by %s" % self.env.user.name})
        return True

    def action_floor_release(self):
        self.write({"floor_on_hold": False, "floor_hold_reason": False})
        return True


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        for picking in self.filtered(lambda p: p.picking_type_code == "outgoing"):
            held = picking.move_line_ids.mapped("lot_id").filtered("floor_on_hold")
            if held:
                raise UserError(
                    "%s cannot be delivered: lot %s is on hold (%s). Release the lot first, or pick another lot."
                    % (picking.name, ", ".join(held.mapped("name")), "; ".join(r for r in held.mapped("floor_hold_reason") if r) or "no reason given")
                )
        return super().button_validate()
