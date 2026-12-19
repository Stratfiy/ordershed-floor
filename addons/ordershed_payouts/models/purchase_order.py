from odoo import api, fields, models
from odoo.exceptions import UserError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    os_advance_percent = fields.Float(
        "Advance to shop (%)", default=lambda s: s.env.company.os_advance_percent,
        help="Paid to the shop in the next payout batch after the PO is confirmed, then taken off its bill.",
    )
    os_advance_amount = fields.Monetary("Advance", compute="_compute_os_advance", store=True)
    os_advance_payment_id = fields.Many2one("account.payment", "Advance paid", readonly=True, copy=False)
    os_advance_state = fields.Selection(
        [("none", "No advance"), ("due", "To pay"), ("paid", "Paid")],
        "Advance status", compute="_compute_os_advance", store=True,
    )

    @api.depends("os_advance_percent", "amount_total", "state", "os_advance_payment_id")
    def _compute_os_advance(self):
        for po in self:
            po.os_advance_amount = po.currency_id.round(po.amount_total * po.os_advance_percent / 100.0)
            if po.os_advance_payment_id:
                po.os_advance_state = "paid"
            elif po.state == "purchase" and po.os_advance_amount > 0:
                po.os_advance_state = "due"
            else:
                po.os_advance_state = "none"

    def _os_bill_from_upload(self, number, invoice_date, total, filename, content):
        """A shop uploads its tax invoice on the portal: make a draft bill for what is still unbilled,
        attach the file, and tell the team. The bill is posted by us after the goods are inspected."""
        self.ensure_one()
        if self.state != "purchase":
            raise UserError(self.env._("Invoices can be uploaded only for confirmed purchase orders."))
        number = (number or "").strip()
        if not number or not content:
            raise UserError(self.env._("Please give the invoice number and attach the invoice."))
        Move = self.env["account.move"].with_company(self.company_id)
        bill = Move.search([("move_type", "=", "in_invoice"), ("state", "=", "draft"), ("ref", "=", number),
                            ("commercial_partner_id", "=", self.partner_id.commercial_partner_id.id)], limit=1)
        if not bill:
            vals = self._prepare_invoice()
            lines = []
            for pol in self.order_line.filtered(lambda l: not l.display_type):
                qty = pol.product_qty - pol.qty_invoiced
                if pol.uom_id.compare(qty, 0) <= 0:
                    continue
                line = pol._prepare_account_move_line()
                line["quantity"] = qty
                lines.append(fields.Command.create(line))
            if not lines:
                raise UserError(self.env._("Everything on this order has already been billed."))
            vals.update({"ref": number, "invoice_line_ids": lines})
            bill = Move.with_context(default_move_type="in_invoice").create(vals)
        bill.write({"invoice_date": invoice_date or fields.Date.context_today(self), "os_shop_total": total or 0.0})
        attachment = self.env["ir.attachment"].create({
            "name": filename or "%s.pdf" % number, "res_model": "account.move", "res_id": bill.id,
            "raw": content,
        })
        bill.message_post(body=self.env._("Invoice %(number)s uploaded by the shop on the portal.", number=number),
                          attachment_ids=attachment.ids)
        self.message_post(body=self.env._("The shop uploaded invoice %(number)s. Draft bill %(bill)s is waiting for inspection.",
                                          number=number, bill=bill.display_name))
        return bill
