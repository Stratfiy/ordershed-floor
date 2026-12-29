# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models

# the 12 steps of an order, grouped into what a buyer wants to know
PHASES = [("Request", ("received", "pricing")), ("Quote", ("quoted",)), ("Ordered", ("confirmed", "placed")), ("Making", ("making",)),
          ("Checked", ("testing", "ready")), ("Shipped", ("shipped",)), ("Delivered", ("delivered", "invoiced", "closed"))]


class ResUsers(models.Model):
    _inherit = "res.users"

    def _os_app_on(self):
        """The new buyer screens: ordershed_app.on is 1 for every buyer; until then only the logins
        listed in ordershed_app.pilots (comma-separated) see them."""
        get = self.env["ir.config_parameter"].sudo().get_str
        if str(get("ordershed_app.on") or "0").strip() == "1":
            return True
        return (self.sudo().login or "").strip().lower() in {p.strip().lower() for p in (get("ordershed_app.pilots") or "").split(",") if p.strip()}

    def _os_app(self):
        """What the buyer's menu shows, or None for the public, our team and shops that never bought."""
        if not self or self._is_public() or not self._is_portal() or not self._os_app_on():
            return None
        company = self.sudo().partner_id.commercial_partner_id
        catalogue = "os_is_seller" in company._fields and company.os_is_seller
        if company.os_is_supplier_only() or (catalogue and not company.customer_rank):
            return None
        env = self.env
        tasks = env["os.agent.task"].sudo().search([("company_id", "=", company.id), ("state", "=", "waiting")])
        return {
            "company": company, "sells": company.os_supplier_type, "catalogue": catalogue,
            "approvals": len(tasks.filtered(lambda t: t._is_open())),
            "low": env["os.buyer.item"].sudo().search_count([("company_id", "=", company.id), ("low", "=", True)]),
            "offers": len(company._os_open_offers()),
            "initials": "".join(w[0] for w in (self.name or "?").split()[:2]).upper(),
        }


class ResPartner(models.Model):
    _inherit = "res.partner"

    def _os_open_offers(self):
        """Orders with offers this buyer has not chosen from yet."""
        jobs = self.env["os.supplier.job"].sudo().search([("os_shown", "=", True), ("state", "=", "open"), ("os_chosen_id", "=", False),
                                                          ("sale_id.partner_id", "child_of", self.id), ("sale_id.state", "in", ("draft", "sent"))])
        return jobs.sale_id

    def _os_home(self):
        """The buyer's home page, from the records only."""
        self.ensure_one()
        env, company = self.env, self
        orders = env["sale.order"].sudo().search([("partner_id", "child_of", company.id), ("state", "!=", "cancel"), "|", ("state", "!=", "draft"),
                                                  ("os_from_portal", "=", True)], order="id desc", limit=60)
        paths = {o: o.os_path() for o in orders}
        offers = company._os_open_offers()
        tasks = env["os.agent.task"].sudo().search([("company_id", "=", company.id), ("state", "=", "waiting")]).filtered(lambda t: t._is_open())
        items = env["os.buyer.item"].sudo().search([("company_id", "=", company.id)])
        todo = [("tag", "Choose an offer for %s" % (o.client_order_ref or o.name), "Compare price, date and delivery record", "/my/offers/%d" % o.id, "Compare") for o in offers]
        for o, path in paths.items():
            if o.state == "sent" and o not in offers:
                todo.append(("card", "%s %s" % ("Pay for" if o.os_prepaid else "Approve", o.client_order_ref or o.name),
                             "%s, valid until %s" % (o.currency_id.format(o.amount_total), o.validity_date.strftime("%d %b")) if o.validity_date
                             else o.currency_id.format(o.amount_total), o.get_portal_url(), "Pay" if o.os_prepaid else "Open"))
            elif path["problem"]:
                todo.append(("alert", o.client_order_ref or o.name, path["problem"], o.get_portal_url(), "Open"))
        todo += [("check", t.title, t.detail or "", "/my/agents/%d" % t.id, "Review") for t in tasks]
        bills = env["account.move"].sudo().search([("commercial_partner_id", "=", company.id), ("move_type", "=", "out_invoice"),
                                                   ("state", "=", "posted"), ("amount_residual", ">", 0)])
        busy = orders.filtered(lambda o: o.state == "sale" and paths[o]["key"] != "closed")
        done = {"request": bool(orders), "stock": bool(items),
                "apps": bool(env["os.mailbox"].sudo().search_count([("company_id", "=", company.id)], limit=1)
                             or env["os.chat.hook"].sudo().search_count([("company_id", "=", company.id)], limit=1))}
        return {"todo": todo[:8], "more": max(len(todo) - 8, 0), "orders": orders[:8], "busy": len(busy), "low": len(items.filtered("low")), "items": len(items),
                "to_pay": company.env.company.currency_id.format(sum(bills.mapped("amount_residual"))), "overdue": bool(bills.filtered(
                    lambda b: b.invoice_date_due and b.invoice_date_due < fields.Date.context_today(self))), "outlook": bool(env["os.mailbox"]._app()), "setup": None if all(done.values()) else done}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _os_phases(self):
        """[(label, state)] for the progress bar: done, now or next."""
        self.ensure_one()
        path = self.os_path()
        now = next((n for n, (_l, keys) in enumerate(PHASES) if path["key"] in keys), -1)
        last = path["key"] in ("delivered", "invoiced", "closed")
        return {"list": [(label, "done" if n < now or (n == now and last) else "now" if n == now else "next") for n, (label, _k) in enumerate(PHASES)],
                "label": path["label"], "problem": path["problem"], "next": path["next"], "cancelled": path["key"] == "cancelled"}
