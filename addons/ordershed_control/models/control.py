# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError

from odoo.addons.ordershed_crew.models.one_ai import ROUTES

SWITCHES = {"bot_team": "floor_akbar.on", "bot_public": "floor_akbar.public", "bot_ai": "floor_akbar.ai", "buyer_app": "ordershed_app.on", "supplier_app": "ordershed_vendor.on",
            "crew_request": "ordershed_crew.request", "crew_price": "ordershed_crew.price", "crew_chase": "ordershed_crew.chase", "crew_buyer": "ordershed_crew.buyer", "crew_alone": "ordershed_crew.alone"}


def _running(env):
    """Confirmed orders that are not paid and closed yet. The step is worked out from the records, so it is read, not searched."""
    Sale = env["sale.order"]
    return Sale.search([("state", "=", "sale")], limit=1000).filtered(lambda o: o.sudo().os_path()["key"] != "closed").ids if Sale.has_access("read") else []


def _lists(env):
    """key: (title, model, domain). Every number on the page is one of these lists, opened by a click."""
    now = fields.Datetime.now()
    portal, live = ("os_from_portal", "=", True), ("is_sample", "=", False)
    return {
        "to_price": ("Requests to price", "sale.order", [("state", "=", "draft"), portal]),
        "quoted": ("Quotes waiting for the buyer", "sale.order", [("state", "=", "sent")]),
        "running": ("Orders running", "sale.order", [("id", "in", _running(env))]),
        "buyer_problem": ("Problems reported by buyers", "os.order.update", [("step", "=", "problem_buyer"), ("create_date", ">", now - timedelta(days=30))]),
        "new_shops": ("Suppliers to verify", "os.vendor.check", [("state", "=", "submitted")]),
        "jobs_open": ("Jobs open for quotes", "os.supplier.job", [("state", "=", "open"), live]),
        "shop_quotes": ("Shop quotes to choose from", "os.supplier.quote", [("state", "=", "sent"), ("job_id.state", "=", "open"), live]),
        "questions": ("Shop questions to answer", "os.supplier.query", [("state", "=", "open")]),
        "unanswered": ("Orders a shop has not accepted", "purchase.order", [("state", "=", "purchase"), ("os_answer", "in", ("waiting", "declined"))]),
        "certificates": ("Certificates to check", "os.vendor.file", [("state", "=", "sent"), ("kind", "!=", "photo")]),
        "on_the_way": ("Shipments on the way", "os.vendor.shipment", [("state", "=", "sent")]),
        "shop_problem": ("Problems reported by shops", "os.order.update", [("step", "=", "problem"), ("create_date", ">", now - timedelta(days=30))]),
        "payouts": ("Payouts that need a person", "os.payout.step", [("state", "in", ("hold", "failed"))]),
        "agent_work": ("Work to approve", "os.work", [("state", "=", "waiting")]),
        "enquiries": ("Open enquiries", "crm.lead", [("probability", "<", 100)]),
        "approvals": ("Approvals waiting", "tier.review", [("status", "=", "pending")]),
        "chats": ("Decibyl chats to check", "akbar.chat", [("review", "=", "check")]),
        "late_todos": ("To-dos that are late", "mail.activity", [("date_deadline", "<", now.date())]),
    }


class Control(models.TransientModel):
    _name = "os.control"
    _description = "OrderShed control page"

    name = fields.Char(default="Control", readonly=True)
    is_admin = fields.Boolean(compute="_compute_ready")
    bot_team = fields.Boolean("Decibyl for our team")
    bot_public = fields.Boolean("Decibyl for website visitors, buyers and suppliers")
    bot_ai = fields.Boolean("Use AI: Decibyl, the agents and reading files")
    ai_first = fields.Selection(ROUTES, "First choice", required=True, default="nova")
    ai_second = fields.Selection(ROUTES + [("none", "No backup")], "Backup", required=True, default="claude_key")
    ai_result = fields.Text(readonly=True)
    buyer_app = fields.Boolean("New buyer screens for every buyer")
    supplier_app = fields.Boolean("Supplier app: sign-up, verification, orders, shipments")
    crew_request = fields.Boolean("Request agent: reads what buyers send")
    crew_price = fields.Boolean("Price agent: asks and reminds shops")
    crew_chase = fields.Boolean("Chasing agent: follows orders at shops")
    crew_buyer = fields.Boolean("Buyer agent: follows up quotes and delays")
    crew_alone = fields.Boolean("Reminders to shops go out without asking us")
    pilots = fields.Char("Buyers who see them first")
    prepaid = fields.Boolean("Buyers pay before work starts")
    outlook = fields.Char(compute="_compute_ready")
    razorpay = fields.Char("Automatic payouts", compute="_compute_ready")
    rates = fields.Char("Rate card", compute="_compute_ready")

    to_price = fields.Integer(compute="_compute_counts")
    quoted = fields.Integer(compute="_compute_counts")
    running = fields.Integer(compute="_compute_counts")
    buyer_problem = fields.Integer(compute="_compute_counts")
    new_shops = fields.Integer(compute="_compute_counts")
    jobs_open = fields.Integer(compute="_compute_counts")
    shop_quotes = fields.Integer(compute="_compute_counts")
    questions = fields.Integer(compute="_compute_counts")
    unanswered = fields.Integer(compute="_compute_counts")
    certificates = fields.Integer(compute="_compute_counts")
    on_the_way = fields.Integer(compute="_compute_counts")
    shop_problem = fields.Integer(compute="_compute_counts")
    payouts = fields.Integer(compute="_compute_counts")
    agent_work = fields.Integer(compute="_compute_counts")
    enquiries = fields.Integer(compute="_compute_counts")
    approvals = fields.Integer(compute="_compute_counts")
    chats = fields.Integer(compute="_compute_counts")
    late_todos = fields.Integer(compute="_compute_counts")

    @api.model
    def default_get(self, fields_list):
        vals, get = super().default_get(fields_list), self.env["ir.config_parameter"].sudo().get_str
        for name, key in SWITCHES.items():
            vals[name] = (get(key) or ("1" if name == "bot_team" else "0")).strip().lower() in ("1", "true", "yes", "on")
        first, second = get("floor_akbar.ai_first"), get("floor_akbar.ai_second")
        vals["ai_first"] = first if first in dict(ROUTES) else "nova"
        vals["ai_second"] = second if second in dict(ROUTES) or second == "none" else "claude_key"
        vals["pilots"] = get("ordershed_app.pilots") or ""
        vals["prepaid"] = self.env.company.sudo().os_prepaid
        return vals

    def _compute_counts(self):
        """Counted with the person's own rights; -1 hides a line they may not open."""
        counts = {}
        for key, (_title, model, domain) in _lists(self.env).items():
            open_to_me = model in self.env and self.env[model].has_access("read")  # an app may not be installed
            counts[key] = self.env[model].search_count(domain) if open_to_me else -1
        for page in self:
            page.update(counts)

    def _compute_ready(self):
        get = self.env["ir.config_parameter"].sudo().get_str
        rates = self.env["akbar.rate"].sudo().search_count([])
        for page in self:
            page.is_admin = self.env.user.has_group("base.group_system")
            page.outlook = "Ready to connect" if self.env["os.mailbox"].sudo()._app() else "Not set up: needs a Microsoft app registration"
            page.razorpay = "Ready" if all(get("ordershed_deals.razorpayx_" + k) for k in ("key_id", "key_secret", "account")) else "Not set up: a person pays, Floor keeps the list"
            page.rates = "%d rates" % rates if rates else "Empty: Decibyl gives no rough estimates"

    def open_list(self):
        title, model, domain = _lists(self.env)[self.env.context["what"]]
        return {"type": "ir.actions.act_window", "name": title, "res_model": model, "view_mode": "list,form", "domain": domain, "context": {"create": False}}

    def save_switches(self):
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError("Only an administrator can change these switches.")
        put = self.env["ir.config_parameter"].sudo().set_str
        for name, key in SWITCHES.items():
            put(key, "1" if self[name] else "0")
        put("floor_akbar.ai_first", self.ai_first)
        put("floor_akbar.ai_second", self.ai_second)
        put("ordershed_app.pilots", ",".join(p.strip().lower() for p in (self.pilots or "").split(",") if p.strip()))
        self.env.company.sudo().os_prepaid = self.prepaid
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"message": "Saved. The change is live now.", "type": "success"}}

    def test_ai(self):
        """One tiny question to each AI, so the admin sees which ones really work."""
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError("Only an administrator can test the AI.")
        self.ai_result = "\n".join("%s %s: %s" % ("✓" if worked else "✗", name, words) for name, worked, words in self.env["akbar.brain"]._test_routes())
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form", "target": "current"}
