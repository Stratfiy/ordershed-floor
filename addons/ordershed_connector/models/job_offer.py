# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""OrderShed job offers inside a supplier's Floor.

OrderShed sends a pre-priced offer; the shop accepts, counters or declines.
On acceptance Floor creates the sales order (customer: OrderShed) and the
manufacturing order. The job's stage then follows the shop's own documents:
production, final inspection, delivery, invoice and payment. Every stage
change is tracked, which is what OrderShed reads back.
"""

from odoo import api, fields, models
from odoo.exceptions import UserError

STAGES = [
    ("offered", "New offer"),
    ("countered", "Counter sent"),
    ("declined", "Declined"),
    ("accepted", "Accepted"),
    ("in_production", "In production"),
    ("inspection", "Inspection"),
    ("ready", "Ready to dispatch"),
    ("dispatched", "Dispatched"),
    ("invoiced", "Invoiced"),
    ("paid", "Paid"),
    ("cancelled", "Cancelled"),
]


class OrdershedJobOffer(models.Model):
    _name = "ordershed.job.offer"
    _description = "OrderShed job"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(
        string="Job", required=True, readonly=True, copy=False, default="New"
    )
    ordershed_ref = fields.Char(string="OrderShed job no.", tracking=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )
    currency_id = fields.Many2one(related="company_id.currency_id")
    partner_id = fields.Many2one(
        "res.partner",
        string="Customer",
        required=True,
        default=lambda self: self.env.ref(
            "ordershed_connector.partner_ordershed", raise_if_not_found=False
        ),
        help="Jobs are always for OrderShed; the end buyer is not shown.",
    )

    # what OrderShed asks for
    part_number = fields.Char(string="Part no.", required=True)
    part_name = fields.Char(string="Part", required=True)
    material = fields.Char()
    tolerance = fields.Char()
    finish = fields.Char()
    quantity = fields.Float(required=True, default=1.0)
    unit_price = fields.Monetary(string="Price per part", required=True)
    amount_total = fields.Monetary(
        string="Job value", compute="_compute_amount_total", store=True
    )
    due_date = fields.Date(string="Ship by", required=True, tracking=True)
    respond_by = fields.Datetime(string="Reply by")
    drawing_ids = fields.Many2many("ir.attachment", string="Drawings")
    notes = fields.Html(string="Notes from OrderShed")

    # the shop's answer
    state = fields.Selection(
        [
            ("offered", "Offered"),
            ("countered", "Countered"),
            ("declined", "Declined"),
            ("accepted", "Accepted"),
            ("cancelled", "Cancelled"),
        ],
        default="offered",
        required=True,
        copy=False,
    )
    counter_price = fields.Monetary(string="Your price per part")
    counter_date = fields.Date(string="Your ship-by date")
    counter_note = fields.Text(string="Note to OrderShed")
    decline_reason = fields.Char()

    # the shop's own documents
    product_id = fields.Many2one(
        "product.product", string="Your part", copy=False, tracking=True
    )
    sale_order_id = fields.Many2one("sale.order", readonly=True, copy=False)
    production_id = fields.Many2one("mrp.production", readonly=True, copy=False)
    picking_ids = fields.One2many(related="sale_order_id.picking_ids")
    invoice_ids = fields.Many2many(related="sale_order_id.invoice_ids")
    inspection_ids = fields.One2many("qc.inspection", "ordershed_job_id")

    stage = fields.Selection(
        STAGES,
        compute="_compute_stage",
        store=True,
        tracking=True,
        group_expand="_expand_stages",
    )
    progress = fields.Integer(compute="_compute_stage", store=True)
    accepted_on = fields.Datetime(readonly=True, copy=False)
    timeline_html = fields.Html(
        string="Order timeline", compute="_compute_timeline_html", sanitize=False
    )

    @api.depends("quantity", "unit_price")
    def _compute_amount_total(self):
        for job in self:
            job.amount_total = job.quantity * job.unit_price

    def _timeline_events(self):
        """(label, datetime or False) for every step, from the shop's own documents."""
        self.ensure_one()
        mo = self.production_id
        inspection = self.inspection_ids.filtered(lambda i: i.state == "success")[:1]
        picking = self.picking_ids.filtered(lambda p: p.state == "done")[:1]
        invoice = self.invoice_ids.filtered(lambda m: m.state == "posted")[:1]
        paid = invoice.payment_state in ("paid", "in_payment")
        return [
            (self.env._("Offer received"), self.create_date),
            (self.env._("Accepted"), self.accepted_on),
            (self.env._("Production started"), mo.date_start if mo.state in ("progress", "to_close", "done") else False),
            (self.env._("Production finished"), mo.date_finished if mo.state == "done" else False),
            (self.env._("Final inspection passed"), inspection.date_done),
            (self.env._("Dispatched"), picking.date_done),
            (self.env._("Invoiced to OrderShed"), invoice and invoice.create_date),
            (self.env._("Paid by OrderShed"), paid and invoice.write_date),
        ]

    @api.depends("stage")
    def _compute_timeline_html(self):
        for job in self:
            rows = []
            for label, when in job._timeline_events():
                done = bool(when)
                stamp = fields.Datetime.context_timestamp(job, when).strftime("%d %b, %H:%M") if when else ""
                rows.append(
                    f'<li class="d-flex align-items-center gap-2 py-1 {"" if done else "text-muted"}">'
                    f'<span class="rounded-circle d-inline-block" style="width:10px;height:10px;'
                    f'background:{"#1D4F73" if done else "#d0d5db"}"></span>'
                    f'<span class="{"fw-semibold" if done else ""}">{label}</span>'
                    f'<span class="ms-auto small text-muted">{stamp}</span></li>'
                )
            job.timeline_html = '<ul class="list-unstyled m-0">' + "".join(rows) + "</ul>"

    @api.model
    def _expand_stages(self, stages, domain):
        return [key for key, _label in STAGES if key not in ("declined", "cancelled")]

    @api.depends(
        "state",
        "production_id.state",
        "inspection_ids.state",
        "sale_order_id.picking_ids.state",
        "sale_order_id.invoice_ids.state",
        "sale_order_id.invoice_ids.payment_state",
    )
    def _compute_stage(self):
        order = [key for key, _label in STAGES]
        for job in self:
            stage = job.state
            if job.state == "accepted":
                mo = job.production_id
                invoices = job.invoice_ids.filtered(lambda m: m.state == "posted")
                pickings = job.picking_ids.filtered(lambda p: p.state != "cancel")
                if invoices and all(
                    m.payment_state in ("paid", "in_payment") for m in invoices
                ):
                    stage = "paid"
                elif invoices:
                    stage = "invoiced"
                elif pickings and all(p.state == "done" for p in pickings):
                    stage = "dispatched"
                elif job.inspection_ids.filtered(lambda i: i.state == "success"):
                    stage = "ready"
                elif mo.state == "done" or job.inspection_ids.filtered(
                    lambda i: i.state in ("draft", "ready", "waiting", "failed")
                ):
                    stage = "inspection"
                elif mo.state in ("progress", "to_close"):
                    stage = "in_production"
            job.stage = stage
            job.progress = (
                0
                if stage in ("declined", "cancelled", "countered", "offered")
                else int(100 * (order.index(stage) - 2) / (order.index("paid") - 2))
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("ordershed.job.offer") or "New"
                )
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Answers to OrderShed
    # ------------------------------------------------------------------
    def _check_open(self):
        for job in self:
            if job.state not in ("offered", "countered"):
                raise UserError(self.env._("This offer has already been answered."))

    def action_accept(self):
        self._check_open()
        for job in self:
            job._ensure_product()
            order = self.env["sale.order"].create(job._prepare_sale_order())
            order.action_confirm()
            production = self.env["mrp.production"].create(job._prepare_production())
            production.action_confirm()
            job.write(
                {
                    "state": "accepted",
                    "accepted_on": fields.Datetime.now(),
                    "sale_order_id": order.id,
                    "production_id": production.id,
                }
            )
            job.message_post(
                body=self.env._(
                    "Accepted. Sales order %(so)s and manufacturing order %(mo)s "
                    "created. OrderShed has been told.",
                    so=order.name,
                    mo=production.name,
                )
            )
        return True

    def action_counter(self):
        self._check_open()
        for job in self:
            if not job.counter_price and not job.counter_date:
                raise UserError(
                    self.env._("Enter your price or your ship-by date first.")
                )
            job.state = "countered"
            job.message_post(
                body=self.env._(
                    "Counter sent to OrderShed: %(price)s per part, ship by %(date)s.",
                    price=job.counter_price or job.unit_price,
                    date=job.counter_date or job.due_date,
                )
            )
        return True

    def action_decline(self):
        self._check_open()
        self.write({"state": "declined"})
        for job in self:
            job.message_post(
                body=self.env._("Declined: %s", job.decline_reason or "-")
            )
        return True

    def action_counter_agreed(self):
        """OrderShed agreed to the counter: the offer is open again at the new terms."""
        for job in self.filtered(lambda j: j.state == "countered"):
            job.write(
                {
                    "state": "offered",
                    "unit_price": job.counter_price or job.unit_price,
                    "due_date": job.counter_date or job.due_date,
                }
            )
        return True

    # ------------------------------------------------------------------
    # Building the shop's documents
    # ------------------------------------------------------------------
    def _ensure_product(self):
        self.ensure_one()
        if self.product_id:
            return self.product_id
        Product = self.env["product.product"]
        product = Product.search(
            [
                ("default_code", "=", self.part_number),
                ("company_id", "in", (False, self.company_id.id)),
            ],
            limit=1,
        )
        if not product:
            product = Product.create(
                {
                    "name": self.part_name,
                    "default_code": self.part_number,
                    "type": "consu",
                    "is_storable": True,
                    "sale_ok": True,
                    "list_price": self.unit_price,
                    "taxes_id": [(6, 0, self.company_id.account_sale_tax_id.ids)],
                }
            )
        if not self.env["mrp.bom"]._bom_find(product).get(product):
            self._create_default_bom(product)
        self.product_id = product
        return product

    def _create_default_bom(self, product):
        material = self.material or self.env._("Raw material")
        Product = self.env["product.product"]
        raw = Product.search([("name", "=", material), ("is_storable", "=", True)], limit=1)
        if not raw:
            raw = Product.create(
                {
                    "name": material,
                    "type": "consu",
                    "is_storable": True,
                    "sale_ok": False,
                }
            )
        workcenter = self.env["mrp.workcenter"].search(
            [("company_id", "in", (False, self.company_id.id))], limit=1
        ) or self.env["mrp.workcenter"].create({"name": self.env._("CNC machine")})
        return self.env["mrp.bom"].create(
            {
                "product_tmpl_id": product.product_tmpl_id.id,
                "product_id": product.id,
                "product_qty": 1,
                "bom_line_ids": [(0, 0, {"product_id": raw.id, "product_qty": 1})],
                "operation_ids": [
                    (
                        0,
                        0,
                        {
                            "name": self.env._("Machining"),
                            "workcenter_id": workcenter.id,
                            "time_cycle_manual": 30,
                        },
                    )
                ],
            }
        )

    def _prepare_sale_order(self):
        self.ensure_one()
        return {
            "partner_id": self.partner_id.id,
            "company_id": self.company_id.id,
            "client_order_ref": self.ordershed_ref or self.name,
            "commitment_date": self.due_date,
            "order_line": [
                (
                    0,
                    0,
                    {
                        "product_id": self.product_id.id,
                        "product_uom_qty": self.quantity,
                        "price_unit": self.unit_price,
                    },
                )
            ],
        }

    def _prepare_production(self):
        self.ensure_one()
        bom = self.env["mrp.bom"]._bom_find(self.product_id)[self.product_id]
        return {
            "product_id": self.product_id.id,
            "product_qty": self.quantity,
            "bom_id": bom.id,
            "origin": f"{self.sale_order_id.name or ''} {self.name}".strip(),
            "date_deadline": self.due_date,
            "company_id": self.company_id.id,
        }

    # ------------------------------------------------------------------
    # Next steps from the job
    # ------------------------------------------------------------------
    def action_inspect(self):
        self.ensure_one()
        if not self.production_id:
            raise UserError(self.env._("Accept the job first."))
        test = self.company_id.ordershed_final_test_id
        if not test:
            raise UserError(
                self.env._("Set the final inspection in OrderShed settings first.")
            )
        Inspection = self.env["qc.inspection"]
        inspection = self.inspection_ids.filtered(
            lambda i: i.state not in ("canceled", "failed")
        )[:1]
        if not inspection:
            inspection = Inspection.create(
                {
                    "object_id": f"mrp.production,{self.production_id.id}",
                    "product_id": self.product_id.id,
                    "qty": self.quantity,
                    "test": test.id,
                    "ordershed_job_id": self.id,
                    "inspection_lines": Inspection._prepare_inspection_lines(test),
                }
            )
        return self._open(inspection)

    def action_create_invoice(self):
        self.ensure_one()
        order = self.sale_order_id
        if not order:
            raise UserError(self.env._("Accept the job first."))
        if not order.invoice_ids:
            invoice = order._create_invoices()
            invoice.action_post()
        return self._open(order.invoice_ids[:1])

    def action_open_sale_order(self):
        return self._open(self.sale_order_id)

    def action_open_production(self):
        return self._open(self.production_id)

    def action_open_delivery(self):
        return self._open(self.picking_ids.filtered(lambda p: p.state != "cancel")[:1])

    def action_open_invoice(self):
        return self._open(self.invoice_ids[:1])

    def action_open_inspection(self):
        return self._open(self.inspection_ids[:1])

    def _open(self, record):
        if not record:
            return False
        return {
            "type": "ir.actions.act_window",
            "res_model": record._name,
            "res_id": record.id,
            "views": [(False, "form")],
            "target": "current",
        }
