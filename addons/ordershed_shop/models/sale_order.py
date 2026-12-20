import re

from markupsafe import Markup, escape

from odoo import fields, models
from odoo.exceptions import UserError

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)
MAX_SENDS = 5


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    os_quoted = fields.Boolean(
        string="Quoted price",
        help="Made-to-order line priced by OrderShed. The shop never reprices it from the pricelist.",
        copy=True,
    )
    os_pending_id = fields.Many2one("os.cart.pending", string="From waiting line", copy=False, index="btree_not_null")

    def _compute_price_unit(self):
        # A quoted price never comes from the pricelist: not on a pricelist change, not when
        # taxes change at checkout (for example a buyer in another state), not on a quantity edit.
        return super(SaleOrderLine, self.filtered(lambda line: not line.os_quoted))._compute_price_unit()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_from_portal = fields.Boolean("Sent by the buyer on the portal", copy=False, index=True)

    os_pending_ids = fields.One2many("os.cart.pending", "order_id", string="Lines waiting for a price")

    def _get_update_prices_lines(self):
        return super()._get_update_prices_lines().filtered(lambda line: not line.os_quoted)

    os_approval_sent = fields.Integer("Sent for approval", copy=False, readonly=True)

    def _os_send_for_approval(self, email, note=""):
        """The buyer sends the cart to a manager who must OK the spend. The manager gets a read-only link
        (no login) and replies to the buyer; we only record that it was sent."""
        self.ensure_one()
        email = (email or "").strip()
        if not EMAIL.match(email):
            raise UserError(self.env._("Please enter a valid email address."))
        if self.os_approval_sent >= MAX_SENDS:
            raise UserError(self.env._("This cart has already been sent %s times.", MAX_SENDS))
        if not self.order_line.filtered(lambda l: not l.display_type):
            raise UserError(self.env._("The cart is empty."))
        self._portal_ensure_token()
        url = self.get_base_url() + self.get_portal_url()
        buyer = self.partner_id
        rows = Markup("").join(
            Markup("<tr><td>%s</td><td style='text-align:right'>%s</td><td style='text-align:right'>%s</td></tr>") % (
                line.product_id.display_name or line.name, "%g" % line.product_uom_qty,
                self.env["ir.qweb.field.monetary"].value_to_html(line.price_subtotal, {"display_currency": self.currency_id}))
            for line in self.order_line.filtered(lambda l: not l.display_type))
        waiting = self.os_pending_ids.filtered(lambda p: p.state in ("pending", "priced"))
        body = Markup(
            "<p>%(who)s of %(company)s would like your approval for this order on OrderShed.</p>"
            "%(note)s"
            "<table style='border-collapse:collapse;width:100%%'><tr><th style='text-align:left'>Item</th>"
            "<th style='text-align:right'>Qty</th><th style='text-align:right'>Amount</th></tr>%(rows)s</table>"
            "<p><b>Total %(total)s</b> (incl. GST)%(waiting)s</p>"
            "<p><a href='%(url)s'>Open the order</a> (no login needed). Reply to this email to approve or ask a question.</p>"
        ) % {
            "who": buyer.name, "company": buyer.commercial_partner_id.name,
            "note": Markup("<p><i>%s</i></p>") % note.strip()[:500] if note and note.strip() else "",
            "rows": rows,
            "total": self.env["ir.qweb.field.monetary"].value_to_html(self.amount_total, {"display_currency": self.currency_id}),
            "waiting": Markup(", plus %s made-to-order part(s) still being priced") % len(waiting) if waiting else "",
            "url": escape(url),
        }
        self.env["mail.mail"].sudo().create({
            "subject": self.env._("Approval needed: %(company)s order %(name)s, %(total)s",
                                  company=buyer.commercial_partner_id.name, name=self.name,
                                  total=self.currency_id.format(self.amount_total)),
            "email_to": email, "email_from": self.company_id.email_formatted or self.env.user.email_formatted,
            "reply_to": buyer.email_formatted or self.company_id.email_formatted,
            "body_html": body, "model": self._name, "res_id": self.id, "auto_delete": False,
        })
        self.os_approval_sent += 1
        self.message_post(body=self.env._("Sent to %(email)s for approval.", email=email))
        return True
