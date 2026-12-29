# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Our own rate card for rough estimates. Empty until the team fills it: no rate, no estimate."""
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AkbarRate(models.Model):
    _name = "akbar.rate"
    _description = "Rate for rough estimates"
    _order = "process, material"

    process = fields.Char(required=True, help="e.g. CNC turning")
    material = fields.Char(required=True, help="e.g. EN8")
    setup = fields.Monetary("Setup per order", help="Charged once, however many parts.")
    per_kg = fields.Monetary("Price per kg of finished part", required=True, help="Our selling price: material, work and margin together.")
    min_order = fields.Monetary("Smallest order value")
    spread = fields.Float("Shown range (± %)", default=25.0, help="25 shows 750 to 1,250 for a price of 1,000.")
    max_kg = fields.Float("Heaviest part (kg)", default=20.0, help="Above this Decibyl gives no estimate.")
    checked_on = fields.Date("Rates checked on", default=fields.Date.context_today, required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")

    @api.constrains("per_kg", "spread", "setup", "min_order")
    def _check_values(self):
        for rate in self:
            if rate.per_kg <= 0 or rate.setup < 0 or rate.min_order < 0 or not 5 <= rate.spread <= 80:
                raise ValidationError("Enter a price per kg above zero, and a range between 5% and 80%.")

    def _estimate(self, weight_kg, quantity):
        """(low, high) for the whole order, before GST and freight. Fixed arithmetic."""
        self.ensure_one()
        middle = max(self.setup + self.per_kg * weight_kg * quantity, self.min_order)
        swing = self.spread / 100.0
        return round(middle * (1 - swing), -1), round(middle * (1 + swing), -1)
