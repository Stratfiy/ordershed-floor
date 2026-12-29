# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What a supplier does: processes and machines for makers, a catalogue for sellers, or both. Jobs reach only the shops they fit."""
from odoo import api, fields, models
from odoo.exceptions import UserError


class Process(models.Model):
    _name = "os.process"
    _description = "Manufacturing process"
    _order = "sequence, name"

    name = fields.Char(required=True)
    group = fields.Selection([("machining", "Machining"), ("sheet", "Sheet metal and fabrication"), ("forming", "Moulding, casting and forging"),
                              ("additive", "3D printing"), ("finish", "Finishing and treatment"), ("electro", "Electronics and wiring")], required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class Machine(models.Model):
    _name = "os.vendor.machine"
    _description = "Supplier machine"
    _order = "id"

    shop_id = fields.Many2one("res.partner", "Supplier", required=True, ondelete="cascade", index=True)
    name = fields.Char("Machine", required=True)
    count = fields.Integer("How many", default=1)
    size = fields.Char("Largest part")
    tolerance = fields.Char("Best tolerance")


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_makes = fields.Boolean("Makes parts to drawing")
    os_process_ids = fields.Many2many("os.process", string="Processes")
    os_machine_ids = fields.One2many("os.vendor.machine", "shop_id", "Machines")
    os_materials = fields.Char("Materials they work with")
    os_paused = fields.Boolean("Not taking new jobs", help="The supplier switched this on: no new jobs are sent until it is off again.")


class SupplierJob(models.Model):
    _inherit = "os.supplier.job"

    process_id = fields.Many2one("os.process", "Main process", help="Only suppliers who chose this process see the job. Empty: every supplier at the trust level sees it.")
    need_material = fields.Boolean("Material certificate needed", default=True)
    need_report = fields.Boolean("Inspection report needed", default=True)

    @api.onchange("process_id")
    def _onchange_process(self):
        if self.process_id:
            self.process = self.process_id.name

    def visible_to(self, supplier):
        if not super().visible_to(supplier):
            return False
        company = supplier.commercial_partner_id.sudo()
        if self.is_sample or not self.env["res.users"]._os_vendor_on():
            return True
        if self.process_id and self.process_id not in company.os_process_ids:
            return False
        return not company.os_paused or bool(self.quote_ids.filtered(lambda q: q.supplier_id == company))

    def _fits(self):
        """Verified suppliers this job fits."""
        self.ensure_one()
        shops = self.env["res.partner"].sudo().search([("os_supplier_type", "!=", False), ("parent_id", "=", False), ("os_trust", "in", ("verified", "trusted"))])
        return shops.filtered(lambda s: s.os_process_ids and self.visible_to(s))

    def action_open(self):
        drafts = self.filtered(lambda j: j.state == "draft")
        res = super().action_open()
        if self.env["res.users"]._os_vendor_on() and not self.env.context.get("os_crew"):  # the price agent writes to the shops a person chose
            for job in drafts.filtered(lambda j: not j.is_sample and j.process_id):
                shops = job._fits()
                for shop in shops:
                    shop._os_tell("New job: %s" % job.title, "<p>%s, %g %s%s.</p><p>Send your own price and days, or skip it if it does not fit.</p>" % (
                        shop._os_safe(job.title), job.quantity, shop._os_safe(job.uom), ", needed by %s" % job.needed_by.strftime("%d %b") if job.needed_by else ""),
                        "/my/jobs/%d" % job.id, "See the job")
                job.message_post(body="Sent to %d matching supplier%s." % (len(shops), "" if len(shops) == 1 else "s"))
        return res


class SupplierQuote(models.Model):
    _inherit = "os.supplier.quote"

    def action_award(self):
        on = self.env["res.users"]._os_vendor_on()
        if on and not self.job_id.is_sample and not self.supplier_id._os_verified():
            raise UserError("%s is not verified yet. Finish the verification first, then place the order." % self.supplier_id.name)
        res = super().action_award()
        if on:
            self.job_id.purchase_id.write({"os_need_material": self.job_id.need_material, "os_need_report": self.job_id.need_report})
        return res
