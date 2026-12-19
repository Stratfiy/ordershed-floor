"""Read-only MCP tools for the shop, added to Floor's /mcp endpoint."""

from odoo import api, fields, models

from odoo.addons.floor_mcp.models.floor_mcp import LIMIT, _schema


class FloorMcp(models.AbstractModel):
    _inherit = "floor.mcp"

    @api.model
    def _tools(self):
        tools = super()._tools()
        tools.update({
            "shop_waiting_for_price": (
                "Made-to-order parts in buyers' carts that shops are still pricing, or that are priced "
                "and not yet added: part, buyer, quantity, price promised by, price, status.",
                _schema({"limit": LIMIT}),
            ),
            "shop_buyers_on_terms": (
                "Buyers approved to pay in 30 days: credit limit, unpaid invoices, credit still free.",
                _schema({"limit": LIMIT}),
            ),
        })
        return tools

    def _tool_shop_waiting_for_price(self, limit=None):
        limit = self._limit(limit)
        if not self._can("os.cart.pending"):
            return self.NOT_AVAILABLE
        Pending = self.env["os.cart.pending"]
        domain = [("state", "in", ("pending", "priced"))]
        now = fields.Datetime.now()
        return {
            "count": Pending.search_count(domain),
            "lines": [
                {"id": p.id, "part": p.name, "buyer": p.partner_id.commercial_partner_id.display_name,
                 "quantity": p.product_qty, "reference": p.reference or None,
                 "price_promised_by": self._day(p.promised_at),
                 "late": bool(p.state == "pending" and p.promised_at and p.promised_at < now),
                 "price_each": p.price_unit or None, "status": dict(p._fields["state"].selection)[p.state],
                 "cart": p.order_id.name or None}
                for p in Pending.search(domain, order="promised_at, id", limit=limit)
            ],
        }

    def _tool_shop_buyers_on_terms(self, limit=None):
        limit = self._limit(limit)
        if not self._can("res.partner") or not self.env.user.has_group("account.group_account_readonly") \
                and not self.env.user.has_group("account.group_account_invoice"):
            return self.NOT_AVAILABLE
        buyers = self.env["res.partner"].search(
            [("os_terms_approved", "=", True), ("parent_id", "=", False)], order="name", limit=limit)
        return {
            "currency": self.env.company.currency_id.name,
            "buyers": [
                {"buyer": b.display_name, "credit_limit": b.credit_limit, "unpaid_invoices": b.credit,
                 "ordered_not_invoiced": b.credit_to_invoice, "credit_free": b.os_credit_available}
                for b in buyers
            ],
        }
