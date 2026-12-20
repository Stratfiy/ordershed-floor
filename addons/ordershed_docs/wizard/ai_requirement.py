"""AI reads what a buyer sent (an email, a pasted list, a spreadsheet, a PDF or photo) into quote lines.

Nothing is added until a person has looked at the lines and pressed Add. Catalogue lines are matched to our
products by part number or name; anything we would make to drawing goes in as a custom line, and can be
posted to suppliers as a job.
"""
import base64
import csv
import io

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

INSTRUCTIONS = (
    "You read purchase requirements for an industrial parts supplier in India. Extract every item the buyer "
    "wants. Never invent items, quantities, materials or dates: if something is missing, leave it empty and "
    "put a question in 'question'. kind is 'catalogue' for standard bought-out parts (bearings, fasteners, "
    "motors, seals, electrical, raw material) and 'custom' for parts made to the buyer's drawing "
    "(machined, sheet metal, moulded, printed, fabricated). confidence is 0 to 1."
)
SCHEMA = (
    'Return {"lines": [{"description": "", "part_number": "", "quantity": 0, "unit": "pcs", '
    '"kind": "catalogue|custom", "material": "", "process": "", "needed_by": "", "question": "", '
    '"confidence": 0.0}], "buyer_notes": ""}'
)


def _sheet_text(name, data):
    low = name.lower()
    if low.endswith(".csv") or low.endswith(".txt"):
        return data.decode("utf-8", "replace")
    if low.endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        out = io.StringIO()
        w = csv.writer(out)
        for ws in wb.worksheets:
            out.write("# sheet %s\n" % ws.title)
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i > 2000:
                    break
                if any(c not in (None, "") for c in row):
                    w.writerow(["" if c is None else c for c in row])
        return out.getvalue()
    return None


class OsAiRequirement(models.TransientModel):
    _name = "os.ai.requirement"
    _description = "Read a requirement with AI"

    order_id = fields.Many2one("sale.order", required=True)
    text = fields.Text("What the buyer sent")
    file = fields.Binary("File (Excel, CSV, PDF or photo)")
    file_name = fields.Char()
    line_ids = fields.One2many("os.ai.requirement.line", "wizard_id", "Lines found")
    buyer_notes = fields.Text(readonly=True)
    state = fields.Selection([("ask", "Ask"), ("review", "Review")], default="ask")

    def action_read(self):
        self.ensure_one()
        text, files = self.text or "", []
        if self.file:
            data = base64.b64decode(self.file)
            name = self.file_name or "file"
            sheet = _sheet_text(name, data)
            if sheet is not None:
                text += "\n\nFile %s:\n%s" % (name, sheet[:60000])
            elif name.lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
                files.append((name, data))
            else:
                raise UserError("Send Excel, CSV, PDF or a photo. Other files: paste the text instead.")
        if not text.strip() and not files:
            raise UserError("Paste what the buyer sent, or attach their file.")
        ans = self.env["os.ai"].ask_json(INSTRUCTIONS, text + "\n\n" + SCHEMA, files=files, max_tokens=8000)
        lines = []
        for ln in ans.get("lines") or []:
            if not (ln.get("description") or ln.get("part_number")):
                continue
            try:
                qty = float(ln.get("quantity") or 0)
            except (TypeError, ValueError):
                qty = 0.0
            try:
                conf = float(ln.get("confidence") or 0)
            except (TypeError, ValueError):
                conf = 0.0
            lines.append(Command.create({
                "description": (ln.get("description") or ln.get("part_number"))[:250],
                "part_number": (ln.get("part_number") or "")[:80],
                "quantity": qty,
                "unit": (ln.get("unit") or "pcs")[:20],
                "kind": "custom" if ln.get("kind") == "custom" else "catalogue",
                "material": (ln.get("material") or "")[:120],
                "process": (ln.get("process") or "")[:120],
                "needed_by": (ln.get("needed_by") or "")[:40],
                "question": (ln.get("question") or "")[:250],
                "confidence": conf,
            }))
        self.write({"line_ids": [Command.clear()] + lines, "buyer_notes": ans.get("buyer_notes") or "", "state": "review"})
        self.order_id.os_requirement = self.text or self.order_id.os_requirement
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form", "target": "new"}

    def action_add(self):
        self.ensure_one()
        so = self.order_id
        custom_product = self.env.ref("ordershed_supplier.product_made_to_drawing")
        Product = self.env["product.product"]
        cmds = []
        for ln in self.line_ids.filtered("use"):
            product = Product
            if ln.kind == "catalogue":
                if ln.part_number:
                    product = Product.search([("default_code", "=ilike", ln.part_number), ("sale_ok", "=", True)], limit=1)
                if not product:
                    product = Product.search([("name", "=ilike", ln.description), ("sale_ok", "=", True)], limit=1)
            name = ln.description
            extra = ", ".join(x for x in [ln.part_number and "Part no. %s" % ln.part_number, ln.material, ln.process] if x)
            if extra:
                name += " (%s)" % extra
            cmds.append(Command.create({
                "product_id": (product or custom_product).id,
                "name": name,
                "product_uom_qty": ln.quantity or 1.0,
            }))
            if ln.kind == "custom" and ln.make_job:
                self.env["os.supplier.job"].create({
                    "title": ln.description[:120], "part_number": ln.part_number, "material": ln.material,
                    "process": ln.process, "quantity": ln.quantity or 1.0, "uom": ln.unit,
                    "description": "From %s. %s" % (so.name, ln.question or ""),
                })
        if not cmds:
            raise UserError("Tick at least one line to add.")
        so.write({"order_line": cmds})
        questions = [l.question for l in self.line_ids.filtered("use") if l.question]
        if questions or self.buyer_notes:
            so.message_post(body="AI read the requirement. Notes: %s%s" % (
                self.buyer_notes or "", ("<br/>To confirm: " + "; ".join(questions)) if questions else ""))
        return {"type": "ir.actions.act_window_close"}


class OsAiRequirementLine(models.TransientModel):
    _name = "os.ai.requirement.line"
    _description = "Line found by AI"

    wizard_id = fields.Many2one("os.ai.requirement", required=True, ondelete="cascade")
    use = fields.Boolean("Add", default=True)
    description = fields.Char(required=True)
    part_number = fields.Char("Part no.")
    quantity = fields.Float()
    unit = fields.Char()
    kind = fields.Selection([("catalogue", "Catalogue"), ("custom", "Made to drawing")], default="catalogue")
    material = fields.Char()
    process = fields.Char()
    needed_by = fields.Char()
    question = fields.Char("Ask the buyer")
    confidence = fields.Float()
    make_job = fields.Boolean("Post job to suppliers")
