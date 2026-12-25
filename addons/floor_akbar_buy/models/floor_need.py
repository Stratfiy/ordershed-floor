# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""A buying request: what someone needs, before any vendor is asked. All quotes for it hang together here."""
from odoo import api, fields, models


class FloorNeed(models.Model):
    _name = "floor.need"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _description = "Buying request"
    _order = "id desc"

    name = fields.Char("Number", required=True, readonly=True, copy=False, default="New")
    user_id = fields.Many2one("res.users", "Asked by", required=True, default=lambda self: self.env.user, readonly=True)
    needed_by = fields.Date()
    reason = fields.Text("Why it is needed")
    line_ids = fields.One2many("floor.need.line", "need_id", "Items")
    purchase_ids = fields.One2many("purchase.order", "floor_need_id", "Quotes and orders")
    refused = fields.Boolean(tracking=True)
    state = fields.Selection(
        [("asked", "Asked"), ("quotes", "Getting prices"), ("ordered", "Ordered"), ("received", "Received"), ("refused", "Refused")],
        compute="_compute_state", string="Status")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)

    @api.depends("refused", "purchase_ids.state", "purchase_ids.receipt_status")
    def _compute_state(self):
        for need in self:
            orders = need.sudo().purchase_ids.filtered(lambda p: p.state != "cancel")
            bought = orders.filtered(lambda p: p.state in ("purchase", "done"))
            need.state = ("refused" if need.refused else "received" if bought and all(p.receipt_status == "full" for p in bought)
                          else "ordered" if bought else "quotes" if orders else "asked")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["name"] = self.env["ir.sequence"].sudo().next_by_code("floor.need") or "New"
        return super().create(vals_list)


class FloorNeedLine(models.Model):
    _name = "floor.need.line"
    _description = "Buying request item"

    need_id = fields.Many2one("floor.need", required=True, ondelete="cascade", index=True)
    product_id = fields.Many2one("product.product", "Item in Floor")
    name = fields.Char("Item", required=True)
    quantity = fields.Float(required=True, default=1.0, digits="Product Unit")
    uom_id = fields.Many2one("uom.uom", "Unit", required=True, default=lambda self: self.env.ref("uom.product_uom_unit"))
