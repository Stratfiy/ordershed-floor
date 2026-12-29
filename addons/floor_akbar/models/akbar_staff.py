# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Decibyl for people who work in Floor. Every look-up runs as that person, with that person's rights."""
import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError

_logger = logging.getLogger(__name__)

# what people call it -> (model, fields to show). Apps that are not installed are left out by themselves.
MODULES = {
    "enquiries": ("crm.lead", "partner_name contact_name stage_id user_id create_date"),
    "contacts": ("res.partner", "is_company city phone email"),
    "sales": ("sale.order", "partner_id state amount_total commitment_date client_order_ref delivery_status invoice_status"),
    "purchase": ("purchase.order", "partner_id state amount_total date_planned origin receipt_status"),
    "supplier jobs": ("os.supplier.job", "title process quantity state needed_by quote_count"),
    "production": ("mrp.production", "product_id product_qty state date_deadline origin"),
    "machines": ("maintenance.equipment", "category_id serial_no"),
    "maintenance": ("maintenance.request", "equipment_id stage_id schedule_date maintenance_type"),
    "inspection": ("qc.inspection", "state date_done"),
    "inspection reports": ("os.inspection", "sale_id purchase_id result date"),
    "quality issues": ("mgmtsystem.nonconformity", "partner_id stage_id create_date"),
    "stock": ("product.product", "default_code qty_available virtual_available uom_id"),
    "shipments": ("stock.picking", "partner_id state scheduled_date date_done origin picking_type_code"),
    "invoices": ("account.move", "partner_id move_type state payment_state amount_total amount_residual invoice_date_due"),
    "projects": ("project.project", "user_id date task_count"),
    "tasks": ("project.task", "project_id stage_id user_ids date_deadline"),
    "customer support": ("helpdesk.ticket", "partner_id stage_id user_id create_date"),
    "people": ("hr.employee", "job_title department_id work_email"),
    "applicants": ("hr.applicant", "job_id stage_id create_date"),
    "calendar": ("calendar.event", "start stop user_id location"),
    "documents": ("document.page", "write_date"),
}


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    @api.model
    def _here(self):
        return [name for name, (model, _f) in MODULES.items() if model in self.env and self.env[model].has_access("read")]

    @api.model
    def _about(self, chat):
        lines = super()._about(chat)
        if chat._is_staff():
            lines.append("You are talking to %s, who works here. Amounts are in %s. They see only what their login allows." % (
                chat.user_id.name, self.env.company.currency_id.name))
            here = self._page_record(chat)
            if here:
                lines.append("On their screen now: %s %s. \"This\" or \"it\" may mean that." % (here._description.lower(), here.display_name))
        return lines

    @api.model
    def _hello(self, chat):
        if not chat._is_staff():
            return super()._hello(chat)
        rows = self._attention()
        first = chat.user_id.name.split(" ")[0]
        if not rows:
            return "Hello %s. Nothing is waiting right now. What do you need?" % first, []
        return "Hello %s. %d %s attention today." % (first, len(rows), "thing needs" if len(rows) == 1 else "things need"), [
            {"type": "list", "rows": [[r["what"], str(r["how_many"])] for r in rows[:6]]}]

    @api.model
    def _menu(self, chat):
        if not chat._is_staff():
            return super()._menu(chat)
        items = [{"label": "What needs attention?", "do": "attention"}]
        if "production" in self._here():
            items.append({"label": "Jobs running late", "do": "late_jobs"})
        return items + [{"label": "Make a to-do", "form": "todo"}]

    @api.model
    def _tools(self, chat):
        tools = super()._tools(chat)
        if chat._is_staff():
            for name, (what, schema) in self.env["floor.mcp"]._tools().items():
                tools["floor_" + name] = (what, schema["properties"], [])
            tools["needs_attention"] = ("What is late, waiting or stuck across the company today.", {}, [])
            tools["search_floor"] = (
                "Find records in one Floor app by name, number or company, with their main details.",
                {"app": {"type": "string", "enum": self._here()}, "text": {"type": "string"}}, ["app", "text"])
        return tools

    def _use(self, turn, call):
        name = call.get("name") or ""
        if turn.chat._is_staff() and name.startswith("floor_") and name in self._tools(turn.chat):
            # Floor's own look-ups check their arguments and rights themselves
            result = self.env["floor.mcp"]._call(name[6:], call.get("input") or {})["content"][0]["text"]
            turn.log.append({"tool": name, "asked": call.get("input"), "result": result[:6000]})
            turn.learn(result)
            return result[:20000]
        return super()._use(turn, call)

    @api.model
    def _page_record(self, chat):
        """The record open on the person's screen, if they may read it. Taken from the page address."""
        parts = [p for p in (chat.page or "").split("/") if p]
        if len(parts) < 3 or parts[0] != "odoo" or not parts[-1].isdigit():
            return None
        slug = parts[-2]
        if slug.startswith("m-"):
            slug = slug[2:]
        model = slug if slug in self.env else None
        if not model:
            domain = [("id", "=", int(slug[7:]))] if slug.startswith("action-") and slug[7:].isdigit() else [("path", "=", slug)]
            model = self.env["ir.actions.act_window"].sudo().search(domain, limit=1).res_model
        if not model or model not in self.env or self.env[model]._abstract or not self.env[model].has_access("read"):
            return None
        record = self.env[model].browse(int(parts[-1])).exists()
        return record if record and record.has_access("read") else None

    # ------------------------------------------------------------ look-ups
    @api.model
    def _attention(self):
        """The same list as the owner's daily summary, but only from apps this person can open."""
        needed = [m for m in ("crm.lead", "sale.order", "account.move", "stock.picking", "mrp.production") if m in self.env]
        if not hasattr(self.env.company, "_floor_summary_rows") or not all(self.env[m].has_access("read") for m in needed):
            return self._attention_small()
        try:
            with self.env.cr.savepoint():
                rows = self.env.company._floor_summary_rows()
        except AccessError:
            return []
        except Exception:
            _logger.exception("Decibyl: the summary failed")
            return []
        return [{"what": label, "how_many": count, "which": str(detail)} for label, count, detail in rows]

    @api.model
    def _attention_small(self):
        """For logins that see only part of the company."""
        Mcp, rows = self.env["floor.mcp"], []
        late = Mcp._tool_list_jobs(status="late", limit=5)
        if late.get("total_matching"):
            rows.append({"what": "Jobs past their date", "how_many": late["total_matching"], "which": ", ".join(j["job"] for j in late["jobs"])})
        waiting = Mcp._tool_pending_approvals().get("waiting_for_me")
        if waiting:
            rows.append({"what": "Waiting for your approval", "how_many": len(waiting), "which": ", ".join(w["document"] for w in waiting[:5])})
        return rows

    def _look_needs_attention(self, turn):
        return {"rows": self._attention() or "nothing waiting that this login can see"}

    def _look_search_floor(self, turn, app="", text=""):
        if app not in self._here():
            raise ValueError("app must be one of: %s" % ", ".join(self._here()))
        model, names = MODULES[app]
        Model = self.env[model]
        found = Model.browse([i for i, _n in Model.name_search((text or "")[:80], limit=8)])
        if not found:
            extra = [f for f in ("origin", "client_order_ref", "partner_name", "email_from", "title", "default_code")
                     if f in Model._fields and Model._fields[f].store]
            for field in extra:
                found = Model.search([(field, "ilike", (text or "")[:80])], limit=8)
                if found:
                    break
        base = self.env["ir.config_parameter"].sudo().get_str("web.base.url")
        rows = []
        for rec in found:
            row = {"name": rec.display_name, "open": "%s/odoo/%s/%s" % (base, model, rec.id)}
            for field in names.split():
                if field not in Model._fields:
                    continue
                try:
                    value = rec[field]
                except AccessError:
                    continue
                if isinstance(value, models.BaseModel):
                    value = ", ".join(value.mapped("display_name"))
                elif Model._fields[field].type == "selection":
                    value = dict(Model._fields[field]._description_selection(self.env)).get(value)
                if value not in (False, None, ""):
                    row[Model._fields[field].string] = str(value)
            rows.append(row)
        turn.cards.append({"type": "links", "items": [{"label": r["name"], "url": r["open"]} for r in rows[:5]]}) if rows else None
        return {"app": app, "found": rows}

    # ------------------------------------------------------------ buttons
    def _do_attention(self, chat):
        rows = self._attention()
        if not rows:
            return "Nothing is waiting that you can see.", []
        return "This is what needs attention.", [{"type": "list", "rows": [[r["what"], str(r["how_many"]), r["which"]] for r in rows]}]

    def _do_late_jobs(self, chat):
        if "production" not in self._here():
            return "Production is not open to your login.", []
        jobs = self.env["floor.mcp"]._tool_list_jobs(status="late", limit=10)["jobs"]
        if not jobs:
            return "No job is late.", []
        return "These jobs are past their date.", [{"type": "list", "rows": [
            [j["job"], j["part"], "due %s" % (j["due"] or "-")] for j in jobs]}]

    # ------------------------------------------------------------ to-do
    @api.model
    def _forms(self, chat):
        forms = super()._forms(chat)
        if chat._is_staff():
            forms["todo"] = {"title": "Make a to-do", "button": "Add to my to-dos", "fields": [
                ("what", "What needs doing?", "text", True), ("by", "By when", "date", True), ("note", "Note", "long", False)],
                "what": "Add a to-do for the person you are talking to."}
        return forms

    def _run_todo(self, chat, v):
        partner = chat.user_id.partner_id
        partner.sudo().activity_schedule(
            "mail.mail_activity_data_todo", summary=v["what"], note=v.get("note") or False,
            user_id=chat.user_id.id, date_deadline=fields.Date.to_date(v["by"]))
        return "Added to your to-dos for %s." % fields.Date.to_date(v["by"]).strftime("%d %b"), []
