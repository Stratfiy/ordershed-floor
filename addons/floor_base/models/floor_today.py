# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""The Today screen: the whole factory on one page.

Every number is read from the factory's own records with the current user's
access rights. An area only appears when its app is installed and the user
may read it, so the same screen works on every plan.
"""

from datetime import timedelta

from odoo import api, fields, models

OPEN_MO = ("confirmed", "progress", "to_close")


class FloorToday(models.AbstractModel):
    _name = "floor.today"
    _description = "Today screen"

    def _can(self, model):
        return model in self.env and self.env[model].has_access("read")

    def _money(self, amount):
        """Whole currency units; lakh and crore grouping for rupees."""
        currency = self.env.company.currency_id
        digits = f"{abs(round(amount)):d}"
        if currency.name == "INR" and len(digits) > 3:
            head, tail = digits[:-3], digits[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            digits = ",".join([head, *parts, tail]) if head else ",".join([*parts, tail])
        else:
            digits = f"{abs(round(amount)):,d}"
        return f"{'-' if amount < 0 else ''}{currency.symbol}{digits}"

    @api.model
    def _line(self, label, model, domain, tone_if_any=None, value=None):
        count = self.env[model].search_count(domain)
        return {
            "label": label,
            "value": value if value is not None else count,
            "count": count,
            "model": model,
            "domain": domain,
            "tone": tone_if_any if count else "quiet" if value is None else None,
        }

    @api.model
    def get_overview(self):
        env = self.env
        company = env.company
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        local_now = fields.Datetime.context_timestamp(self, now)
        day_start = now - timedelta(
            hours=local_now.hour, minutes=local_now.minute, seconds=local_now.second
        )
        hour = local_now.hour
        greeting = (
            env._("Good morning") if hour < 12
            else env._("Good afternoon") if hour < 17
            else env._("Good evening")
        )
        cdom = [("company_id", "in", (False, company.id))]
        areas, tiles, jobs, offer = [], [], [], None

        # ---------------------------------------------------------- Approvals
        if self._can("tier.review") and "escalation_level" in env["tier.review"]._fields:
            mine = [("status", "=", "pending"), ("reviewer_ids", "in", env.uid)]
            areas.append({
                "key": "approvals", "name": env._("Approvals"), "icon": "thumb_up",
                "lines": [
                    self._line(env._("Waiting for you"), "tier.review", mine, "attention"),
                    self._line(env._("You asked for, not answered yet"), "tier.review",
                               [("requested_by", "=", env.uid), ("status", "in", ("waiting", "pending"))]),
                    self._line(env._("Escalated or nobody is answering"), "tier.review",
                               [("status", "=", "pending"), ("escalation_level", "!=", "none")], "late"),
                ],
            })
            n_mine = env["tier.review"].search_count(mine)
            if n_mine:
                tiles.append({
                    "icon": "thumb_up", "label": env._("Waiting for your approval"),
                    "value": env._("%s documents", n_mine) if n_mine != 1 else env._("1 document"),
                    "note": env._("Open to approve or reject"), "tone": "attention",
                    "model": "tier.review", "domain": mine,
                })

        # ---------------------------------------------------------- OrderShed
        if self._can("ordershed.job.offer"):
            Job = env["ordershed.job.offer"]
            new = Job.search([("state", "=", "offered")], order="respond_by, id", limit=1)
            if new:
                offer = {
                    "id": new.id,
                    "title": env._(
                        "New OrderShed offer: %(qty)s × %(part)s, %(material)s",
                        qty=f"{new.quantity:g}", part=new.part_name, material=new.material or "",
                    ).rstrip(", "),
                    "detail": env._(
                        "%(amount)s, ship by %(date)s, paid within 15 days of acceptance of parts",
                        amount=self._money(new.amount_total),
                        date=new.due_date.strftime("%-d %b"),
                    ),
                }
            areas.append({
                "key": "ordershed", "name": env._("OrderShed jobs"), "icon": "deployed_code",
                "lines": [
                    self._line(env._("Offers to answer"), Job._name, [("state", "=", "offered")], "attention"),
                    self._line(env._("Jobs running"), Job._name,
                               [("stage", "in", ("accepted", "in_production", "inspection", "ready"))]),
                    self._line(env._("Waiting for payment"), Job._name,
                               [("stage", "in", ("dispatched", "invoiced"))]),
                ],
            })

        # -------------------------------------------------------------- Sales
        if self._can("sale.order"):
            lines = [
                self._line(env._("Quotations to follow up"), "sale.order",
                           [("state", "in", ("draft", "sent"))]),
                self._line(env._("Orders to deliver"), "sale.order",
                           [("state", "=", "sale"), ("delivery_status", "in", ("pending", "started", "partial"))]
                           if "delivery_status" in env["sale.order"]._fields else [("state", "=", "sale")]),
                self._line(env._("Orders to invoice"), "sale.order", [("invoice_status", "=", "to invoice")]),
            ]
            if self._can("crm.lead"):
                lines.insert(0, self._line(env._("Enquiries in the pipeline"), "crm.lead",
                                           [("type", "=", "opportunity"), ("probability", "<", 100),
                                            ("active", "=", True)]))
            areas.append({"key": "sales", "name": env._("Sales"), "icon": "sell", "lines": lines})

        # ----------------------------------------------------------- Purchase
        if self._can("purchase.order"):
            areas.append({
                "key": "purchase", "name": env._("Purchase"), "icon": "shopping_cart",
                "lines": [
                    self._line(env._("Requests waiting for a price"), "purchase.order",
                               [("state", "in", ("draft", "sent"))]),
                    self._line(env._("Orders placed, not yet received"), "purchase.order",
                               [("state", "=", "purchase"), ("receipt_status", "in", ("pending", "partial"))]
                               if "receipt_status" in env["purchase.order"]._fields
                               else [("state", "=", "purchase")]),
                    self._line(env._("Supplier bills to pay"), "account.move",
                               [("move_type", "=", "in_invoice"), ("state", "=", "posted"),
                                ("payment_state", "in", ("not_paid", "partial"))], "attention")
                    if self._can("account.move") else None,
                ],
            })

        # --------------------------------------------------------- Production
        if self._can("mrp.production"):
            MO = env["mrp.production"]
            open_dom = [("state", "in", OPEN_MO)]
            late_dom = open_dom + [("date_deadline", "<", now)]
            wait_dom = [("state", "=", "confirmed"), ("reservation_state", "!=", "assigned")]
            areas.append({
                "key": "production", "name": env._("Production"), "icon": "precision_manufacturing",
                "lines": [
                    self._line(env._("On the machines now"), MO._name, [("state", "in", ("progress", "to_close"))]),
                    self._line(env._("Waiting to start"), MO._name, [("state", "=", "confirmed")]),
                    self._line(env._("Waiting for material"), MO._name, wait_dom, "attention"),
                    self._line(env._("Late"), MO._name, late_dom, "late"),
                ],
            })
            os_mos = (
                env["ordershed.job.offer"].search([("production_id", "!=", False)]).production_id
                if self._can("ordershed.job.offer") else MO
            )
            for mo in MO.search(open_dom, order="date_deadline, date_start, id", limit=6):
                step = mo.workorder_ids.filtered(lambda w: w.state not in ("done", "cancel"))[:1]
                due = mo.date_deadline or mo.date_start
                if mo.date_deadline and mo.date_deadline < now:
                    status, tone = env._("Late"), "late"
                elif mo.state in ("progress", "to_close"):
                    status, tone = env._("On the machine"), "good"
                elif mo.reservation_state != "assigned":
                    status, tone = env._("Waiting for material"), "attention"
                else:
                    status, tone = env._("Ready to start"), "quiet"
                jobs.append({
                    "id": mo.id, "name": mo.name, "ordershed": mo in os_mos,
                    "product": mo.product_id.display_name, "qty": f"{mo.product_qty:g}",
                    "machine": step.workcenter_id.name or "",
                    "due": due and fields.Datetime.context_timestamp(self, due).strftime("%-d %b") or "",
                    "status": status, "tone": tone,
                })
            n_open, n_late = MO.search_count(open_dom), MO.search_count(late_dom)
            tiles.append({
                "icon": "description", "label": env._("Jobs open"),
                "value": env._("%s jobs", n_open) if n_open != 1 else env._("1 job"),
                "note": env._("%s late", n_late) if n_late else env._("None late"),
                "tone": "late" if n_late else "quiet",
                "model": MO._name, "domain": open_dom,
            })

        # ----------------------------------------------------------- Machines
        if self._can("mrp.workcenter"):
            WC = env["mrp.workcenter"]
            total = WC.search_count(cdom)
            busy = len(env["mrp.workorder"].search([("state", "=", "progress")]).workcenter_id) if total else 0
            lines = [self._line(env._("Machines"), WC._name, cdom)]
            down = 0
            if self._can("maintenance.request"):
                MR = env["maintenance.request"]
                open_mr = [("state", "not in", ("done", "cancelled"))]
                down_dom = open_mr + [("maintenance_type", "=", "corrective")]
                down = MR.search_count(down_dom)
                lines += [
                    self._line(env._("Breakdowns open"), MR._name, down_dom, "late"),
                    self._line(env._("Services due in 30 days"), MR._name,
                               open_mr + [("maintenance_type", "=", "preventive"),
                                          ("schedule_date", "<=", now + timedelta(days=30))]),
                ]
            areas.append({"key": "machines", "name": env._("Machines"), "icon": "build", "lines": lines})
            tiles.insert(0, {
                "icon": "precision_manufacturing", "label": env._("Machines running"),
                "value": f"{busy} / {total}",
                "note": env._("%s breakdown open", down) if down == 1
                else env._("%s breakdowns open", down) if down else env._("No breakdowns"),
                "tone": "late" if down else "quiet",
                "model": WC._name, "domain": cdom,
            })

        # ------------------------------------------------------------ Quality
        if self._can("qc.inspection"):
            QC = env["qc.inspection"]
            todo = [("state", "in", ("draft", "ready", "waiting"))]
            lines = [
                self._line(env._("Inspections to do"), QC._name, todo, "attention"),
                self._line(env._("Passed in the last 30 days"), QC._name,
                           [("state", "=", "success"), ("date", ">=", now - timedelta(days=30))]),
                self._line(env._("Failed in the last 30 days"), QC._name,
                           [("state", "=", "failed"), ("date", ">=", now - timedelta(days=30))], "late"),
            ]
            issues = 0
            if self._can("mgmtsystem.nonconformity"):
                nc_dom = [("state", "not in", ("done", "cancel"))]
                issues = env["mgmtsystem.nonconformity"].search_count(nc_dom)
                lines.append(self._line(env._("Quality issues open"), "mgmtsystem.nonconformity", nc_dom, "attention"))
            passed, failed = lines[1]["count"], lines[2]["count"]
            tiles.append({
                "icon": "fact_check", "label": env._("Inspections passed"),
                "value": f"{round(100 * passed / (passed + failed))}%" if passed + failed else "–",
                "note": env._("%s quality issue open", issues) if issues == 1
                else env._("%s quality issues open", issues) if issues else env._("Last 30 days"),
                "tone": "attention" if issues else "quiet",
                "model": QC._name, "domain": [],
            })
            areas.append({"key": "quality", "name": env._("Quality"), "icon": "verified", "lines": lines})

        # -------------------------------------------------------------- Stock
        if self._can("stock.picking"):
            SP = env["stock.picking"]
            live = [("state", "in", ("confirmed", "assigned", "waiting"))]
            areas.append({
                "key": "stock", "name": env._("Stock"), "icon": "inventory_2",
                "lines": [
                    self._line(env._("Material arriving"), SP._name, live + [("picking_type_code", "=", "incoming")]),
                    self._line(env._("Goods to dispatch"), SP._name, live + [("picking_type_code", "=", "outgoing")]),
                    self._line(env._("Dispatched today"), SP._name,
                               [("picking_type_code", "=", "outgoing"), ("state", "=", "done"),
                                ("date_done", ">=", day_start)]),
                ],
            })

        # -------------------------------------------------------------- Money
        if self._can("account.move"):
            AM = env["account.move"]
            due_in = [("move_type", "=", "out_invoice"), ("state", "=", "posted"),
                      ("payment_state", "in", ("not_paid", "partial"))]
            due_out = [("move_type", "=", "in_invoice"), ("state", "=", "posted"),
                       ("payment_state", "in", ("not_paid", "partial"))]
            month = [("move_type", "=", "out_invoice"), ("state", "=", "posted"),
                     ("invoice_date", ">=", today.replace(day=1))]
            to_collect = sum(AM.search(due_in).mapped("amount_residual"))
            areas.append({
                "key": "money", "name": env._("Money"), "icon": "currency_rupee",
                "lines": [
                    self._line(env._("Customers owe you"), AM._name, due_in, "attention", self._money(to_collect)),
                    self._line(env._("You owe suppliers"), AM._name, due_out, None,
                               self._money(sum(AM.search(due_out).mapped("amount_residual")))),
                    self._line(env._("Invoiced this month"), AM._name, month, None,
                               self._money(sum(AM.search(month).mapped("amount_untaxed")))),
                ],
            })
            n_due = AM.search_count(due_in)
            tiles.append({
                "icon": "currency_rupee", "label": env._("To collect"),
                "value": self._money(to_collect),
                "note": env._("%s invoice unpaid", n_due) if n_due == 1 else env._("%s invoices unpaid", n_due),
                "tone": "quiet", "model": AM._name, "domain": due_in,
            })

        # ------------------------------------------------------------- People
        if self._can("hr.employee"):
            lines = [self._line(env._("People on the rolls"), "hr.employee", cdom)]
            if self._can("hr.attendance"):
                Att = env["hr.attendance"]
                present = len(Att.search([("check_in", ">=", day_start)]).employee_id)
                lines.append({**self._line(env._("Checked in today"), Att._name, [("check_in", ">=", day_start)]),
                              "value": present, "tone": None})
            if self._can("hr.leave"):
                lines.append(self._line(env._("On leave today"), "hr.leave",
                                        [("state", "=", "validate"), ("date_from", "<=", now), ("date_to", ">=", now)]))
            areas.append({"key": "people", "name": env._("People"), "icon": "group", "lines": lines})

        for area in areas:
            area["lines"] = [line for line in area["lines"] if line]
        return {
            "greeting": f"{greeting}, {company.name}",
            "date": fields.Datetime.context_timestamp(self, now).strftime("%A %-d %B"),
            "tiles": tiles[:4],
            "offer": offer,
            "jobs": jobs,
            "areas": areas,
        }
