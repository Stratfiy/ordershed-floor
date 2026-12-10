# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""What Floor does on its own every day.

On by default (they only reach people inside the company):
    * daily summary email to the company's administrators, only when something needs attention
    * a to-do for the salesperson on a quotation with no reply for three days
    * a to-do for the buyer on a purchase order that is late
    * hourly shop-floor follow-ups: a failed inspection opens a non-conformance and a to-do,
      maintenance due within three days and new breakdown requests raise a to-do,
      and a dispatched order gets its draft invoice with a to-do to check and post it

Off by default (they email customers and vendors; switch the scheduled action on to use them):
    * payment reminders 7, 15 and 30 days after an invoice's due date
    * a reminder to the vendor two days before a purchase order is due

Every part reads only apps that are installed, so the add-on works on a Floor
without Manufacturing, Inventory or Maintenance.
"""

import logging
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

QUOTE_TODO = "Follow up: quotation sent, no reply"
INSPECTION_TODO = "Inspection failed: decide what happens to the parts"
MAINTENANCE_TODO = "Maintenance due in the next 3 days"
BREAKDOWN_TODO = "Breakdown reported: attend to the machine"
INVOICE_TODO = "Order dispatched: check and post the invoice"
LATE_PO_TODO = "Chase the vendor: delivery is late"
REMINDER_DAYS = (7, 15, 30)


class ResCompany(models.Model):
    _inherit = "res.company"

    # ---- daily summary ------------------------------------------------------------------

    def _floor_summary_rows(self):
        """(label, count, detail) for everything that needs attention today in this company."""
        self.ensure_one()
        env = self.env(context=dict(self.env.context, allowed_company_ids=(self | self.child_ids).ids))
        co = [("company_id", "child_of", self.id)]
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()
        rows = []

        def part(label, fn):
            try:
                count, detail = fn()
            except Exception:
                _logger.exception("Daily summary: '%s' failed for %s", label, self.name)
                return
            if count:
                rows.append((label, count, detail))

        def names(records, field="name", limit=4):
            shown = ", ".join(str(r[field] or "") for r in records[:limit])
            return shown + (" and %d more" % (len(records) - limit) if len(records) > limit else "")

        if "crm.lead" in env:
            def leads():
                first = env["crm.stage"].search([], order="sequence, id", limit=1)
                found = env["crm.lead"].search(co + [("type", "=", "opportunity"), ("stage_id", "=", first.id), ("create_date", "<", now - timedelta(days=1))])
                return len(found), names(found)
            part("Enquiries waiting more than a day for a first reply", leads)

        def quotes():
            found = env["sale.order"].search(co + [("state", "=", "sent"), ("date_order", "<", now - timedelta(days=3))])
            return len(found), names(found)
        part("Quotations sent with no reply for 3 days or more", quotes)

        if "stock.picking" in env:
            open_states = ("confirmed", "assigned", "waiting")

            def late(code):
                found = env["stock.picking"].search(co + [("picking_type_code", "=", code), ("state", "in", open_states), ("scheduled_date", "<", now)])
                return len(found), names(found)
            part("Deliveries to customers that are late", lambda: late("outgoing"))
            part("Receipts from vendors that are late", lambda: late("incoming"))

            def due_soon():
                found = env["stock.picking"].search(co + [("picking_type_code", "=", "outgoing"), ("state", "in", open_states), ("scheduled_date", ">=", now), ("scheduled_date", "<", now + timedelta(days=2))])
                return len(found), names(found)
            part("Deliveries due in the next 2 days", due_soon)

        if "stock.warehouse.orderpoint" in env:
            def low_stock():
                rules = env["stock.warehouse.orderpoint"].search(co)
                low = rules.filtered(lambda r: r.qty_forecast < r.product_min_qty)
                return len(low), names(low.mapped("product_id"), "display_name")
            part("Items below their minimum stock", low_stock)

        if "mrp.production" in env:
            def late_mo():
                Production = env["mrp.production"]
                when = "date_deadline" if "date_deadline" in Production._fields else "date_start"
                found = Production.search(co + [("state", "in", ("confirmed", "progress", "to_close")), (when, "<", now)])
                return len(found), names(found)
            part("Manufacturing orders past their date", late_mo)

        def overdue():
            found = env["account.move"].search(co + [("move_type", "=", "out_invoice"), ("state", "=", "posted"), ("payment_state", "in", ("not_paid", "partial")), ("invoice_date_due", "<", today)])
            total = sum(found.mapped("amount_residual"))
            return len(found), "%s %s outstanding" % (self.currency_id.symbol or "", "{:,.0f}".format(total)) if found else ""
        part("Customer invoices overdue", overdue)

        def bills(domain):
            found = env["account.move"].search(co + [("move_type", "=", "in_invoice"), ("state", "=", "posted"), ("payment_state", "in", ("not_paid", "partial"))] + domain)
            total = sum(found.mapped("amount_residual"))
            return len(found), "%s %s to pay" % (self.currency_id.symbol or "", "{:,.0f}".format(total)) if found else ""
        part("Vendor bills due in the next 7 days", lambda: bills([("invoice_date_due", ">=", today), ("invoice_date_due", "<=", today + timedelta(days=7))]))
        part("Vendor bills unpaid for 35 days or more (small suppliers must be paid within 45)", lambda: bills([("invoice_date", "<=", today - timedelta(days=35))]))

        if "maintenance.request" in env:
            def maintenance():
                Request = env["maintenance.request"]
                if "state" in Request._fields:
                    found = Request.search(co + [("state", "not in", ("done", "cancel", "cancelled"))])
                else:
                    found = Request.search(co + [("stage_id.done", "=", False)])
                return len(found), names(found)
            part("Maintenance requests still open", maintenance)

        if hasattr(self, "_floor_extra_summary_rows"):  # add-on floor_shopfloor: certificates, lots on hold, absences
            try:
                rows.extend(self.with_env(env)._floor_extra_summary_rows())
            except Exception:
                _logger.exception("Daily summary: shop-floor lines failed for %s", self.name)

        if "tier.review" in env:
            def approvals():
                found = env["tier.review"].search([("status", "in", ("waiting", "pending"))])
                return len(found), ""
            part("Approvals waiting", approvals)
        return rows

    def _floor_summary_recipients(self):
        self.ensure_one()
        group = self.env.ref("base.group_system")
        users = self.env["res.users"].sudo().search([("share", "=", False), ("company_ids", "in", self.ids)])
        emails = [u.email for u in users if u.id > 1 and u.email and u.has_group("base.group_system")] if group else []
        return emails or ([self.email] if self.email else [])

    def _floor_send_daily_summary(self, to=None):
        """Email the summary. ``to`` overrides the recipients (used when testing)."""
        sent = 0
        for company in self.filtered(lambda c: not c.parent_id):
            rows = company._floor_summary_rows()
            recipients = to or company._floor_summary_recipients()
            if not rows or not recipients:
                continue
            base = self.env["ir.config_parameter"].sudo().get_str("web.base.url") or ""
            lines = Markup("").join(
                Markup('<tr><td style="padding:8px 12px;border-bottom:1px solid #E0EBF8;font-weight:600;text-align:right;width:48px">%s</td>'
                       '<td style="padding:8px 12px;border-bottom:1px solid #E0EBF8">%s<br><span style="color:#55677D;font-size:13px">%s</span></td></tr>')
                % (count, label, detail) for label, count, detail in rows
            )
            body = Markup(
                '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1C2B3F;line-height:1.5">'
                "<p>Good morning. Here is what needs attention at %s today.</p>"
                '<table style="border-collapse:collapse;width:100%%;max-width:640px">%s</table>'
                '<p><a href="%s/odoo">Open Floor</a></p></div>'
            ) % (company.name, lines, base)
            subject = "Floor daily summary: %d %s need attention" % (len(rows), "thing" if len(rows) == 1 else "things")
            self.env["mail.mail"].sudo().create({
                "subject": subject, "body_html": body, "email_to": ", ".join(recipients),
                "email_from": '"%s" <%s>' % ("OrderShed Floor", self.env["ir.mail_server"]._get_default_from_address() or company.email or ""),
                "auto_delete": True,
            }).send()
            sent += 1
        return sent

    # ---- internal follow-ups ------------------------------------------------------------

    @api.model
    def _floor_todo(self, record, summary, user):
        if not user or user.id <= 1:  # nobody, or the system account: give it to the administrator
            user = self.env.ref("base.user_admin")
        if record.activity_ids.filtered(lambda a: a.summary == summary):
            return False
        record.activity_schedule("mail.mail_activity_data_todo", summary=summary, user_id=user.id, date_deadline=fields.Date.context_today(self))
        return True

    @api.model
    def _floor_quote_followups(self):
        orders = self.env["sale.order"].search([("state", "=", "sent"), ("date_order", "<", fields.Datetime.now() - timedelta(days=3))])
        fallback = self.env.ref("base.user_admin")
        return sum(self._floor_todo(order, QUOTE_TODO, order.user_id or fallback) for order in orders)

    @api.model
    def _floor_late_purchase_followups(self):
        orders = self.env["purchase.order"].search([("state", "=", "purchase"), ("date_planned", "<", fields.Datetime.now())])
        if "receipt_status" in orders._fields:
            orders = orders.filtered(lambda o: o.receipt_status != "full")
        fallback = self.env.ref("base.user_admin")
        return sum(self._floor_todo(order, LATE_PO_TODO, order.user_id or fallback) for order in orders)

    # ---- shop-floor follow-ups (hourly) --------------------------------------------------

    @api.model
    def _floor_once(self, record, marker):
        """True the first time ``marker`` is noted on ``record``; False ever after."""
        seen = self.env["mail.message"].sudo().search_count([("model", "=", record._name), ("res_id", "=", record.id), ("body", "ilike", marker)])
        if seen:
            return False
        record.message_post(body="Floor: %s" % marker)
        return True

    @api.model
    def _floor_failed_inspections(self):
        if "qc.inspection" not in self.env:
            return 0
        admin = self.env.ref("base.user_admin")
        done = 0
        for inspection in self.env["qc.inspection"].search([("state", "=", "failed")]):
            if not self._floor_once(inspection, "inspection failed, follow-up raised"):
                continue
            owner = inspection.user if "user" in inspection._fields and inspection.user and inspection.user.id > 1 else admin
            if "mgmtsystem.nonconformity" in self.env:
                picking = inspection.picking_id if "picking_id" in inspection._fields else False
                partner = (picking and picking.partner_id) or inspection.company_id.partner_id or self.env.company.partner_id
                what = inspection.product_id.display_name if "product_id" in inspection._fields and inspection.product_id else ""
                ncr = self.env["mgmtsystem.nonconformity"].create({
                    "name": "Inspection %s failed%s" % (inspection.name, ": %s" % what if what else ""),
                    "description": "Raised by Floor from failed inspection %s%s." % (inspection.name, " on %s" % picking.name if picking else ""),
                    "partner_id": partner.id, "responsible_user_id": owner.id, "manager_user_id": owner.id, "user_id": owner.id,
                })
                inspection.message_post(body="Non-conformance %s opened." % (ncr.display_name or ncr.name))
            lot = inspection.lot_id if "lot_id" in inspection._fields else False
            if lot and "floor_on_hold" in lot._fields and not lot.floor_on_hold:  # add-on floor_shopfloor
                lot.action_floor_hold("Inspection %s failed" % inspection.name)
            self._floor_todo(inspection, INSPECTION_TODO, owner)
            done += 1
        return done

    @api.model
    def _floor_maintenance_alerts(self):
        if "maintenance.request" not in self.env:
            return 0
        Request = self.env["maintenance.request"]
        now = fields.Datetime.now()
        admin = self.env.ref("base.user_admin")

        def owner(request):
            people = request.user_ids if "user_ids" in request._fields else self.env["res.users"]
            people = people or (request.maintenance_team_id.member_ids if request.maintenance_team_id else people)
            return people[:1] or admin
        done = 0
        due = Request.search([("close_date", "=", False), ("schedule_date", "!=", False), ("schedule_date", "<=", now + timedelta(days=3))])
        for request in due:
            if self._floor_once(request, "maintenance due, to-do raised"):
                done += self._floor_todo(request, MAINTENANCE_TODO, owner(request))
        fresh = Request.search([("close_date", "=", False), ("maintenance_type", "=", "corrective"), ("create_date", ">=", now - timedelta(days=1))])
        for request in fresh - due:
            if self._floor_once(request, "breakdown reported, to-do raised"):
                done += self._floor_todo(request, BREAKDOWN_TODO, owner(request))
        return done

    @api.model
    def _floor_invoice_after_dispatch(self):
        if "stock.picking" not in self.env or "sale_id" not in self.env["stock.picking"]._fields:
            return 0
        pickings = self.env["stock.picking"].search([
            ("picking_type_code", "=", "outgoing"), ("state", "=", "done"), ("sale_id", "!=", False),
            ("date_done", ">=", fields.Datetime.now() - timedelta(days=2)),
        ])
        done = 0
        for order in pickings.mapped("sale_id").filtered(lambda o: o.invoice_status == "to invoice"):
            try:
                with self.env.cr.savepoint():
                    invoices = order.with_company(order.company_id)._create_invoices()
            except Exception:
                _logger.exception("Dispatch follow-up: could not draft the invoice for %s", order.name)
                continue
            for invoice in invoices:
                self._floor_todo(invoice, INVOICE_TODO, order.user_id)
                done += 1
        return done

    @api.model
    def _floor_shopfloor_followups(self):
        return {
            "inspections": self._floor_failed_inspections(),
            "maintenance": self._floor_maintenance_alerts(),
            "invoices": self._floor_invoice_after_dispatch(),
        }

    # ---- reminders to customers and vendors (scheduled actions are off until switched on) -

    @api.model
    def _floor_payment_reminders(self):
        today = fields.Date.context_today(self)
        template = self.env.ref("floor_automations.mail_payment_reminder")
        sent = 0
        for days in REMINDER_DAYS:
            invoices = self.env["account.move"].search([
                ("move_type", "=", "out_invoice"), ("state", "=", "posted"),
                ("payment_state", "in", ("not_paid", "partial")), ("invoice_date_due", "=", today - timedelta(days=days)),
            ])
            for invoice in invoices.filtered(lambda m: m.partner_id.email):
                template.send_mail(invoice.id)
                invoice.message_post(body="Payment reminder sent to %s (%d days overdue)." % (invoice.partner_id.email, days))
                sent += 1
        return sent

    @api.model
    def _floor_vendor_reminders(self):
        now = fields.Datetime.now()
        template = self.env.ref("floor_automations.mail_vendor_reminder")
        orders = self.env["purchase.order"].search([("state", "=", "purchase"), ("date_planned", ">=", now + timedelta(days=1)), ("date_planned", "<", now + timedelta(days=2))])
        if "receipt_status" in orders._fields:
            orders = orders.filtered(lambda o: o.receipt_status != "full")
        sent = 0
        for order in orders.filtered(lambda o: o.partner_id.email):
            template.send_mail(order.id)
            order.message_post(body="Delivery reminder sent to %s." % order.partner_id.email)
            sent += 1
        return sent
