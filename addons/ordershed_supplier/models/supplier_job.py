"""Jobs that suppliers quote on, and their quotes.

The team posts a job (a part made to drawing). Suppliers whose trust level is high enough see it on
the portal and send their own price and lead time. We compare quotes, award one, and that becomes a
purchase order to the supplier. Buyers are never shown on the job. Sample jobs let a new supplier try
quoting before real work exists; they can never be awarded.
"""

from datetime import timedelta

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

from .res_partner import TRUST, TRUST_RANK


class SupplierJob(models.Model):
    _name = "os.supplier.job"
    _description = "Job for suppliers to quote"
    _inherit = ["mail.thread"]
    _order = "is_sample, id desc"

    name = fields.Char("Job no.", required=True, readonly=True, copy=False, default="New")
    title = fields.Char("Part", required=True, tracking=True)
    part_number = fields.Char("Part no.")
    process = fields.Char(help="e.g. CNC turning, VMC milling, sheet metal")
    material = fields.Char()
    tolerance = fields.Char()
    finish = fields.Char()
    quantity = fields.Float(required=True, default=1.0)
    uom = fields.Char("Unit", default="pcs")
    needed_by = fields.Date()
    quote_by = fields.Date("Quotes close")
    description = fields.Text("Details for suppliers")
    drawing = fields.Binary(attachment=True, help="Shown only to signed-in suppliers allowed to quote.")
    drawing_name = fields.Char()
    is_sample = fields.Boolean(
        "Sample", help="A practice job for new suppliers. Quotes on it are never awarded.")
    min_trust = fields.Selection(TRUST, "Who can quote", default="new", required=True,
                                 help="Suppliers at this trust level or higher see and quote the job.")
    state = fields.Selection(
        [("draft", "Draft"), ("open", "Open for quotes"), ("awarded", "Awarded"), ("closed", "Closed")],
        default="draft", required=True, tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    markup_percent = fields.Float(
        "Our markup (%)", default=lambda self: self.env.company.os_markup_percent,
        help="Added to the supplier's price to make the buyer's price. Change it per job if needed.")
    quote_ids = fields.One2many("os.supplier.quote", "job_id", "Quotes")
    quote_count = fields.Integer(compute="_compute_quote_count")
    awarded_quote_id = fields.Many2one("os.supplier.quote", readonly=True, copy=False)
    purchase_id = fields.Many2one("purchase.order", "Purchase order", readonly=True, copy=False)

    @api.depends("quote_ids")
    def _compute_quote_count(self):
        for job in self:
            job.quote_count = len(job.quote_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("os.supplier.job") or "New"
        return super().create(vals_list)

    def action_view_purchase(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "purchase.order", "res_id": self.purchase_id.id, "view_mode": "form"}

    def action_open(self):
        self.filtered(lambda j: j.state == "draft").write({"state": "open"})

    def action_close(self):
        self.write({"state": "closed"})
        self.quote_ids.filtered(lambda q: q.state == "sent").write({"state": "lost"})

    def visible_to(self, supplier):
        """True if this supplier (any contact of the company) may see and quote this job."""
        self.ensure_one()
        if self.state != "open":
            return False
        if self.is_sample:
            return True
        return supplier.os_trust_rank() >= TRUST_RANK[self.min_trust]

    def viewable_by(self, supplier):
        """Open jobs the supplier may quote, plus any job they already quoted (to see the result)."""
        self.ensure_one()
        return self.visible_to(supplier) or bool(self.quote_ids.filtered(lambda q: q.supplier_id == supplier))

    @api.model
    def jobs_for(self, supplier):
        jobs = self.sudo().search([("state", "=", "open")])
        return jobs.filtered(lambda j: j.visible_to(supplier))


class SupplierQuote(models.Model):
    _name = "os.supplier.quote"
    _description = "Supplier quote"
    _order = "unit_price"

    job_id = fields.Many2one("os.supplier.job", required=True, ondelete="cascade", index=True)
    supplier_id = fields.Many2one("res.partner", "Supplier", required=True, index=True,
                                  domain=[("is_company", "=", True)])
    trust = fields.Selection(related="supplier_id.os_trust", string="Trust level")
    unit_price = fields.Monetary("Supplier price / unit", required=True)
    lead_days = fields.Integer("Lead time (days)", required=True)
    note = fields.Text()
    state = fields.Selection(
        [("sent", "Sent"), ("awarded", "Awarded"), ("lost", "Not chosen")], default="sent", required=True)
    currency_id = fields.Many2one(related="job_id.currency_id")
    is_sample = fields.Boolean(related="job_id.is_sample", store=True)
    total = fields.Monetary(compute="_compute_prices", string="Supplier total")
    buyer_unit_price = fields.Monetary(compute="_compute_prices", string="Buyer price / unit")
    buyer_total = fields.Monetary(compute="_compute_prices", string="Buyer total")

    _one_quote_per_supplier = models.Constraint(
        "unique(job_id, supplier_id)", "A supplier sends one quote per job; sending again updates it.")

    @api.depends("unit_price", "job_id.quantity", "job_id.markup_percent")
    def _compute_prices(self):
        for q in self:
            qty, cur = q.job_id.quantity, q.currency_id
            q.total = cur.round(q.unit_price * qty) if cur else q.unit_price * qty
            buyer_unit = q.unit_price * (1 + (q.job_id.markup_percent or 0.0) / 100.0)
            q.buyer_unit_price = cur.round(buyer_unit) if cur else buyer_unit
            q.buyer_total = cur.round(buyer_unit * qty) if cur else buyer_unit * qty

    def action_award(self):
        self.ensure_one()
        job = self.job_id
        if job.is_sample:
            raise UserError("Sample jobs are for practice and cannot be awarded.")
        if job.state != "open" or self.state != "sent":
            raise UserError("Only a sent quote on an open job can be awarded.")
        product = self.env.ref("ordershed_supplier.product_made_to_drawing")
        po = self.env["purchase.order"].create({
            "partner_id": self.supplier_id.id,
            "company_id": job.company_id.id,
            "origin": job.name,
            "order_line": [Command.create({
                "product_id": product.id,
                "name": "%s%s%s" % (job.title, " (%s)" % job.part_number if job.part_number else "",
                                    ", %s" % job.material if job.material else ""),
                "product_qty": job.quantity,
                "price_unit": self.unit_price,
                "date_planned": fields.Datetime.now() + timedelta(days=self.lead_days),
            })],
        })
        self.state = "awarded"
        (job.quote_ids - self).filtered(lambda q: q.state == "sent").write({"state": "lost"})
        job.write({"state": "awarded", "awarded_quote_id": self.id, "purchase_id": po.id})
        job.message_post(body="Awarded to %s at %s per unit. Purchase order %s created." % (
            self.supplier_id.name, self.unit_price, po.name))
        return {"type": "ir.actions.act_window", "res_model": "purchase.order", "res_id": po.id, "view_mode": "form"}
