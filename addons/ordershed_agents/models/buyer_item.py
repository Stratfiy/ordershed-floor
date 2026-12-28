# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""A buyer's own stock list. The numbers are the buyer's; fixed code counts, no AI is involved."""
import base64
import csv
import io
import re
import secrets
from datetime import timedelta

import qrcode

from odoo import api, fields, models
from odoo.exceptions import UserError

from .agent_task import show

MAX_ROWS = 2000
COLUMNS = {  # what people call the column -> our field; "particulars" and "quantity" are Tally's names
    "name": ("item", "item name", "name", "description", "item description", "part", "part name", "particulars", "material", "product"),
    "code": ("code", "item code", "part no", "part number", "part no.", "sku", "material code", "item no"),
    "qty": ("qty", "quantity", "stock", "in stock", "closing stock", "closing balance", "current stock", "on hand", "balance"),
    "min_qty": ("min", "minimum", "min qty", "min stock", "minimum stock", "reorder level", "reorder point", "minimum qty"),
    "order_qty": ("order qty", "reorder qty", "reorder quantity", "order quantity"),
    "unit": ("unit", "uom", "units"),
    "place": ("location", "place", "bin", "rack", "store"),
}
WHERE = {name: field for field, names in COLUMNS.items() for name in names}


def number(value):
    """(number, unit) from 12, "1,200" or Tally's "100 nos". (None, "") when there is no number."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), ""
    m = re.match(r"^\s*(-?\d[\d,]*(?:\.\d+)?)\s*([A-Za-z][A-Za-z.]*)?\s*$", str(value or ""))
    return (float(m[1].replace(",", "")), (m[2] or "").strip(".")) if m else (None, "")


class BuyerItem(models.Model):
    _name = "os.buyer.item"
    _description = "Buyer stock item"
    _order = "low desc, name, id"

    company_id = fields.Many2one("res.partner", "Buyer", required=True, index=True, ondelete="cascade")
    user_id = fields.Many2one("res.users", "Asks", required=True, ondelete="cascade", help="Who approves reorders of this item.")
    name = fields.Char("Item", required=True)
    code = fields.Char()
    unit = fields.Char(default="nos")
    place = fields.Char("Where")
    qty = fields.Float("In stock", digits=(16, 3))
    min_qty = fields.Float("Minimum", digits=(16, 3))
    order_qty = fields.Float("Order quantity", digits=(16, 3))
    auto = fields.Boolean("Draft reorders", default=True)
    active = fields.Boolean(default=True)
    low = fields.Boolean(compute="_compute_low", store=True)
    token = fields.Char(default=lambda s: secrets.token_urlsafe(18), groups="base.group_system", copy=False)
    move_ids = fields.One2many("os.buyer.move", "item_id", "History")

    _token_unique = models.Constraint("UNIQUE(token)", "Each label is unique.")
    _qty_positive = models.Constraint("CHECK(qty >= 0 AND min_qty >= 0 AND order_qty >= 0)", "Stock can't be below zero.")

    @api.depends("qty", "min_qty")
    def _compute_low(self):
        for item in self:
            item.low = item.min_qty > 0 and item.qty <= item.min_qty

    def _change(self, kind, qty, who, note=None):
        """used, received or counted. Locked, so two scans at once both count."""
        self.ensure_one()
        item = self.sudo()
        if not 0 <= qty < 1e8 or (kind != "counted" and not qty):
            raise UserError("Please enter a quantity above zero.")
        item.flush_recordset(["qty"])
        self.env.cr.execute("SELECT qty FROM os_buyer_item WHERE id = %s FOR UPDATE", [item.id])
        item.invalidate_recordset(["qty"])
        before = item.qty
        after = {"used": before - qty, "received": before + qty, "counted": qty}[kind]
        if after < 0:
            raise UserError("Only %s %s are in stock. Count the shelf and correct it first." % (show(before), item.unit or ""))
        item.qty = after
        self.env["os.buyer.move"].sudo().create({"item_id": item.id, "kind": kind, "change": after - before, "after": after,
                                                 "who": (who or "")[:120], "note": note})
        self._watch(item.company_id)

    # ------------------------------------------------------------ the stock agent
    def _to_order(self):
        return self.order_qty or max(self.min_qty * 2 - self.qty, 1)

    @api.model
    def _watch(self, company):
        """Draft one reorder for everything that is low and not already asked for."""
        low = self.sudo().search([("company_id", "=", company.id), ("low", "=", True), ("auto", "=", True)])
        week = fields.Datetime.now() - timedelta(days=7)
        for line in self.env["os.agent.line"].sudo().search([("item_id", "in", low.ids)]):
            task = line.task_id
            if (task.state == "waiting"
                    or (task.state == "done" and not line.received and task.order_id and task.order_id.state != "cancel")
                    or (task.state in ("rejected", "expired") and (task.decided_on or task.write_date) > week)):
                low -= line.item_id
        for user in low.user_id:
            items = low.filtered(lambda i: i.user_id == user)
            lines = [(0, 0, {"item_id": i.id, "name": i.name, "code": i.code, "unit": i.unit, "qty": i._to_order()}) for i in items]
            Task = self.env["os.agent.task"].sudo()
            # not emailed yet: add to it, so ten low items make one email
            task = Task.search([("company_id", "=", company.id), ("user_id", "=", user.id), ("agent", "=", "stock"),
                                ("state", "=", "waiting"), ("asked_on", "=", False)], limit=1)
            if task:
                task.line_ids = lines
            else:
                task = Task.create({"company_id": company.id, "user_id": user.id, "agent": "stock", "title": "-", "line_ids": lines})
            names = task.line_ids.mapped("name")
            task.title = "Reorder %s" % (names[0] if len(names) == 1 else "%d low items" % len(names))
            task.detail = "At or below the minimum: %s." % "; ".join(
                "%s has %s left, minimum %s" % (l.name, show(l.item_id.qty), show(l.item_id.min_qty)) for l in task.line_ids[:20])
            task._soon()

    # ------------------------------------------------------------ Excel, CSV, Tally's stock summary saved as Excel
    @api.model
    def _rows(self, filename, data):
        name = (filename or "").lower()
        if name.endswith((".xlsx", ".xlsm")):
            import openpyxl
            try:
                book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                rows = [list(r) for _n, r in zip(range(MAX_ROWS + 50), book.worksheets[0].iter_rows(values_only=True, max_col=40))]
            except Exception as exc:
                raise UserError("I couldn't open that Excel file. Save it again as .xlsx and retry.") from exc
        elif name.endswith((".csv", ".txt")):
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("cp1252", "replace")
            top = text[:2000]
            sep = max(",;\t", key=top.count)
            rows = [r for _n, r in zip(range(MAX_ROWS + 50), csv.reader(io.StringIO(text), delimiter=sep))]
        else:
            raise UserError("Please upload an Excel (.xlsx) or CSV file.")
        for start, row in enumerate(rows[:25]):  # titles may sit above the headings, as in Tally
            heads = [WHERE.get(re.sub(r"\s+", " ", str(c or "")).strip().lower()) for c in row]
            if "name" in heads and "qty" in heads:
                break
            if "name" in heads and start + 1 < len(rows):  # Tally puts "Quantity" one row below "Particulars"
                below = [WHERE.get(re.sub(r"\s+", " ", str(c or "")).strip().lower()) for c in rows[start + 1]]
                if "qty" in below:
                    heads = [(a or (below[i] if i < len(below) else None)) for i, a in enumerate(heads)]
                    heads += below[len(heads):]
                    start += 1
                    break
        else:
            raise UserError('I need a heading row with at least "Item" and "Quantity".')
        out = []
        for row in rows[start + 1:]:
            got = {}
            for field, cell in zip(heads, row):
                if field and field not in got and cell not in (None, ""):
                    got[field] = cell
            title = re.sub(r"\s+", " ", str(got.get("name") or "")).strip()
            if title and title.lower() not in ("total", "grand total"):
                out.append(dict(got, name=title[:200]))
        if not out:
            raise UserError("I found the headings but no items under them.")
        if len(out) > MAX_ROWS:
            raise UserError("Please upload at most %d items at a time." % MAX_ROWS)
        return out

    @api.model
    def _upload(self, user, company, filename, data):
        """Add or correct items. Returns (added, updated, [problems]). An empty minimum keeps the old one."""
        Item, added, updated, problems = self.sudo(), 0, 0, []
        mine = Item.search([("company_id", "=", company.id)])
        by_code = {i.code.lower(): i for i in mine if i.code}
        by_name = {i.name.lower(): i for i in mine}
        done = set()
        quiet = Item.with_context(tracking_disable=True)
        for row in self._rows(filename, data):
            qty, unit = number(row.get("qty", 0))
            if qty is None or qty < 0:
                problems.append("%s: the quantity \"%s\" is not a number I can use" % (row["name"], str(row.get("qty"))[:20]))
                continue
            code = re.sub(r"\.0$", "", str(row.get("code") or "").strip())[:64]
            vals = {"name": row["name"]}
            for key in ("min_qty", "order_qty"):
                n = number(row.get(key))[0]
                if n is not None and n >= 0:
                    vals[key] = n
            if row.get("unit") or unit:
                vals["unit"] = str(row.get("unit") or unit).strip()[:16]
            if row.get("place"):
                vals["place"] = str(row["place"]).strip()[:64]
            if code:
                vals["code"] = code
            item = by_code.get(code.lower()) if code else by_name.get(row["name"].lower())
            if item and item.id in done:
                problems.append("%s is in the file twice; I used the first one" % row["name"])
                continue
            if item:
                before = item.qty
                item.write(dict(vals, qty=qty))
                updated += 1
            else:
                before, item = 0, quiet.create(dict(vals, qty=qty, company_id=company.id, user_id=user.id))
                added += 1
                by_name.setdefault(item.name.lower(), item)
                if code:
                    by_code[code.lower()] = item
            done.add(item.id)
            if qty != before:
                self.env["os.buyer.move"].sudo().create({"item_id": item.id, "kind": "counted", "change": qty - before, "after": qty,
                                                         "who": user.name, "note": "Uploaded: %s" % (filename or "")[:80]})
        self._watch(company)
        return added, updated, problems

    def _label(self):
        """The QR code for the shelf, as an image the page can hold."""
        out = io.BytesIO()
        qrcode.make("%s/s/%s" % (self.get_base_url(), self.sudo().token), box_size=5, border=2).save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


class BuyerMove(models.Model):
    _name = "os.buyer.move"
    _description = "Buyer stock change"
    _order = "id desc"

    item_id = fields.Many2one("os.buyer.item", required=True, index=True, ondelete="cascade")
    kind = fields.Selection([("used", "Used"), ("received", "Received"), ("counted", "Counted")], required=True)
    change = fields.Float(digits=(16, 3))
    after = fields.Float("Stock after", digits=(16, 3))
    who = fields.Char()
    note = fields.Char()
