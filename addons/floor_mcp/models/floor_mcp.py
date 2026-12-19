# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The questions an assistant may ask a factory's Floor. All of them only read.

Every tool runs with the calling user's access rights: a buyer's key cannot see
what the buyer cannot see on screen. A tool whose records the user may not read
answers "not available for this login" instead of failing.
"""

import json
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

OPEN_MO = ("confirmed", "progress", "to_close")
LIMIT = {"type": "integer", "minimum": 1, "maximum": 50, "description": "How many rows at most. Default 20."}


def _schema(properties=None):
    return {"type": "object", "properties": properties or {}, "additionalProperties": False}


TOOLS = {
    "factory_today": (
        "The owner's Today screen: headline figures, open job cards, and counts for approvals, sales, "
        "purchase, production, machines, inspection, stock and invoices. Start here.",
        _schema(),
    ),
    "list_jobs": (
        "Job cards (production orders) that are not finished: part, quantity, machine, due date, status.",
        _schema({
            "status": {"type": "string", "enum": ["all", "late", "running", "waiting_for_material", "ready"],
                       "description": "Which open jobs to list. Default all."},
            "limit": LIMIT,
        }),
    ),
    "list_machines": (
        "Each machine, whether it is running a job now, and any open breakdown or service request.",
        _schema(),
    ),
    "money_to_collect": (
        "Customer invoices not fully paid: customer, invoice date, due date, amount due, days overdue.",
        _schema({"limit": LIMIT}),
    ),
    "bills_to_pay": (
        "Supplier bills not fully paid: supplier, bill date, due date, amount due, days overdue.",
        _schema({"limit": LIMIT}),
    ),
    "orders_to_deliver": (
        "Confirmed customer orders not yet fully delivered: customer, promised date, amount.",
        _schema({"limit": LIMIT}),
    ),
    "pending_approvals": (
        "Documents waiting for this login's approval, and requests this login made that are not answered.",
        _schema(),
    ),
}


class FloorMcp(models.AbstractModel):
    _name = "floor.mcp"
    _description = "MCP tools"

    # ------------------------------------------------------------ protocol
    @api.model
    def _instructions(self):
        return (
            "Read-only view of one factory in OrderShed Floor (%s). Amounts are in %s. "
            "Call factory_today first, then the list tools for detail. Nothing here changes any record."
        ) % (self.env.company.name, self.env.company.currency_id.name)

    @api.model
    def _tools(self):
        """Tool name -> (description, input schema). Other add-ons extend this and add
        a matching `_tool_<name>` method; every tool must only read."""
        return dict(TOOLS)

    @api.model
    def _tool_list(self):
        return [
            {"name": name, "description": description, "inputSchema": schema,
             "annotations": {"readOnlyHint": True, "openWorldHint": False}}
            for name, (description, schema) in self._tools().items()
        ]

    @api.model
    def _call(self, name, arguments):
        tools = self._tools()
        if name not in tools:
            return self._text("Unknown tool: %s" % name, error=True)
        allowed = tools[name][1]["properties"]
        unknown = sorted(set(arguments) - set(allowed))
        if unknown:
            return self._text("Unknown argument: %s" % ", ".join(unknown), error=True)
        try:
            data = getattr(self, "_tool_" + name)(**arguments)
        except (TypeError, ValueError) as exc:
            return self._text("Invalid arguments: %s" % exc, error=True)
        return self._text(json.dumps(data, ensure_ascii=False, default=str))

    @api.model
    def _text(self, text, error=False):
        return {"content": [{"type": "text", "text": text}], "isError": error}

    # -------------------------------------------------------------- helpers
    def _can(self, model):
        return model in self.env and self.env[model].has_access("read")

    def _limit(self, limit):
        if limit is None:
            return 20
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("limit must be a whole number from 1 to 50")
        return limit

    def _day(self, value):
        if not value:
            return None
        if hasattr(value, "hour"):
            value = fields.Datetime.context_timestamp(self, value).date()
        return value.isoformat()

    NOT_AVAILABLE = {"available": False, "reason": "not available for this login"}

    # ---------------------------------------------------------------- tools
    def _tool_factory_today(self):
        over = self.env["floor.today"].get_overview()
        return {
            "factory": self.env.company.name,
            "date": fields.Date.context_today(self).isoformat(),
            "headline": [
                {"label": t["label"], "value": t["value"], "note": t.get("note")} for t in over.get("tiles", [])
            ],
            "areas": [
                {"name": a["name"], "figures": [
                    {"label": line["label"], "value": line["value"]} for line in a.get("lines", []) if line
                ]}
                for a in over.get("areas", [])
            ],
            "jobs_on_the_floor": [
                {k: j.get(k) for k in ("name", "product", "qty", "machine", "due", "status")}
                for j in over.get("jobs", [])
            ],
        }

    def _tool_list_jobs(self, status="all", limit=None):
        if status not in ("all", "late", "running", "waiting_for_material", "ready"):
            raise ValueError("status must be all, late, running, waiting_for_material or ready")
        limit = self._limit(limit)
        if not self._can("mrp.production"):
            return self.NOT_AVAILABLE
        now = fields.Datetime.now()
        domain = [("state", "in", OPEN_MO)]
        if status == "late":
            domain += [("date_deadline", "<", now)]
        elif status == "running":
            domain = [("state", "in", ("progress", "to_close"))]
        elif status == "waiting_for_material":
            domain = [("state", "=", "confirmed"), ("reservation_state", "!=", "assigned")]
        elif status == "ready":
            domain = [("state", "=", "confirmed"), ("reservation_state", "=", "assigned")]
        MO = self.env["mrp.production"]
        jobs = []
        for mo in MO.search(domain, order="date_deadline, date_start, id", limit=limit):
            step = mo.workorder_ids.filtered(lambda w: w.state not in ("done", "cancel"))[:1]
            if mo.date_deadline and mo.date_deadline < now:
                state = "late"
            elif mo.state in ("progress", "to_close"):
                state = "on the machine"
            elif mo.reservation_state != "assigned":
                state = "waiting for material"
            else:
                state = "ready to start"
            jobs.append({
                "job": mo.name, "part": mo.product_id.display_name, "quantity": mo.product_qty,
                "for_order": mo.origin or None, "current_operation": step.name or None,
                "machine": step.workcenter_id.name or None,
                "due": self._day(mo.date_deadline or mo.date_start), "status": state,
            })
        return {"total_matching": MO.search_count(domain), "jobs": jobs}

    def _tool_list_machines(self):
        if not self._can("mrp.workcenter"):
            return self.NOT_AVAILABLE
        running = {}
        if self._can("mrp.workorder"):
            for wo in self.env["mrp.workorder"].search([("state", "=", "progress")]):
                running.setdefault(wo.workcenter_id.id, wo)
        machines = [
            {"machine": wc.name, "running_now": wc.id in running,
             "job": running[wc.id].production_id.name if wc.id in running else None,
             "operation": running[wc.id].name if wc.id in running else None}
            for wc in self.env["mrp.workcenter"].search([])
        ]
        requests = []
        if self._can("maintenance.request"):
            for mr in self.env["maintenance.request"].search(
                [("state", "not in", ("done", "cancelled"))], order="schedule_date, id", limit=50
            ):
                requests.append({
                    "what": mr.name, "machine": mr.equipment_id.name or None,
                    "kind": "breakdown" if mr.maintenance_type == "corrective" else "planned service",
                    "planned_for": self._day(mr.schedule_date), "stage": mr.stage_id.name,
                })
        return {"machines": machines, "open_maintenance": requests}

    def _moves(self, move_type, limit):
        limit = self._limit(limit)
        if not self._can("account.move"):
            return self.NOT_AVAILABLE
        today = fields.Date.context_today(self)
        domain = [("move_type", "=", move_type), ("state", "=", "posted"),
                  ("payment_state", "in", ("not_paid", "partial"))]
        Move = self.env["account.move"]
        rows = []
        for move in Move.search(domain, order="invoice_date_due, id", limit=limit):
            due = move.invoice_date_due
            rows.append({
                "number": move.name, "party": move.partner_id.display_name,
                "date": self._day(move.invoice_date), "due": self._day(due),
                "total": move.amount_total, "amount_due": move.amount_residual,
                "days_overdue": max((today - due).days, 0) if due else 0,
            })
        total = sum(Move.search(domain).mapped("amount_residual"))
        return {"currency": self.env.company.currency_id.name, "total_due": total,
                "count": Move.search_count(domain), "documents": rows}

    def _tool_money_to_collect(self, limit=None):
        return self._moves("out_invoice", limit)

    def _tool_bills_to_pay(self, limit=None):
        return self._moves("in_invoice", limit)

    def _tool_orders_to_deliver(self, limit=None):
        limit = self._limit(limit)
        if not self._can("sale.order"):
            return self.NOT_AVAILABLE
        SO = self.env["sale.order"]
        domain = [("state", "=", "sale")]
        if "delivery_status" in SO._fields:
            domain += [("delivery_status", "in", ("pending", "started", "partial"))]
        return {
            "count": SO.search_count(domain),
            "orders": [
                {"order": so.name, "customer": so.partner_id.display_name,
                 "customer_po": so.client_order_ref or None,
                 "promised": self._day(so.commitment_date), "amount": so.amount_total}
                for so in SO.search(domain, order="commitment_date, id", limit=limit)
            ],
        }

    def _tool_pending_approvals(self):
        if not self._can("tier.review"):
            return self.NOT_AVAILABLE
        Review = self.env["tier.review"]

        def rows(domain):
            out = []
            for review in Review.search(domain, order="id", limit=50):
                record = self.env[review.model].browse(review.res_id).exists()
                out.append({
                    "document": record.display_name if record else "%s,%s" % (review.model, review.res_id),
                    "rule": review.definition_id.name, "asked_by": review.requested_by.name,
                    "asked_on": self._day(review.create_date),
                })
            return out

        return {
            "waiting_for_me": rows([("status", "=", "pending"), ("reviewer_ids", "in", self.env.uid)]),
            "my_requests_not_answered": rows(
                [("requested_by", "=", self.env.uid), ("status", "in", ("waiting", "pending"))]
            ),
        }
