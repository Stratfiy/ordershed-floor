# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""GST return periods.

One record per company and month. "Build return" reads every posted customer
invoice and credit note dated in the month and sorts each line into its GSTR-1
table, using the section the India package already stamps on the line
(``l10n_in_gstr_section``) and its own tax breakdown, so the return always
agrees with the invoices. It stores the file in the GST portal's upload format
and a GSTR-3B summary (outward tax and input credit from vendor bills).

Nothing is sent to the portal from here yet: that is a separate step.
"""

import base64
import json
from collections import defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

B2B = {
    "sale_b2b_regular": ("R", "N"), "sale_b2b_rcm": ("R", "Y"),
    "sale_sez_wp": ("SEWP", "N"), "sale_sez_wop": ("SEWOP", "N"), "sale_deemed_export": ("DE", "N"),
}
CDNR = {
    "sale_cdnr_regular": ("R", "N"), "sale_cdnr_rcm": ("R", "Y"), "sale_cdnr_deemed_export": ("DE", "N"),
    "sale_cdnr_sez_wp": ("SEWP", "N"), "sale_cdnr_sez_wop": ("SEWOP", "N"),
}
CDNUR = {"sale_cdnur_b2cl": "B2CL", "sale_cdnur_exp_wp": "EXPWP", "sale_cdnur_exp_wop": "EXPWOP"}
EXP = {"sale_exp_wp": "WPAY", "sale_exp_wop": "WOPAY"}
NIL = {"sale_nil_rated": "nil_amt", "sale_exempt": "expt_amt", "sale_non_gst_supplies": "ngsup_amt"}
NOT_REPORTED = ("sale_eco_9_5", "sale_composition_supplies", "sale_out_of_scope")
ITC = ("purchase_b2b_regular", "purchase_cdnr_regular", "purchase_imp_goods")
ITC_RCM = ("purchase_b2b_rcm", "purchase_b2c_rcm", "purchase_imp_services", "purchase_cdnr_rcm", "purchase_cdnur_rcm")
TABLES = [
    ("b2b", "4A, 4B, 6B, 6C: B2B invoices"), ("b2cl", "5A: B2C large invoices"), ("b2cs", "7: B2C other"),
    ("exp", "6A: Exports"), ("cdnr", "9B: Credit and debit notes, registered"),
    ("cdnur", "9B: Credit and debit notes, unregistered"), ("nil", "8: Nil rated, exempt and non-GST"),
    ("hsn", "12: HSN summary"),
]


def _r(value):
    return round(value or 0.0, 2)


class FloorGstReturn(models.Model):
    _name = "floor.gst.return"
    _description = "GST return period"
    _order = "date_from desc, id desc"
    _inherit = ["mail.thread"]

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company.root_id, readonly=True)
    date_from = fields.Date("Month", required=True, default=lambda self: date.today().replace(day=1) - relativedelta(months=1),
                            help="Any day in the month; the return covers the whole month.")
    date_to = fields.Date(compute="_compute_date_to", store=True)
    state = fields.Selection([("draft", "Not built"), ("built", "Built"), ("filed", "Filed")], default="draft", required=True, tracking=True)
    built_at = fields.Datetime("Built on", readonly=True)
    line_ids = fields.One2many("floor.gst.return.line", "return_id", readonly=True)
    gstr1_line_ids = fields.One2many("floor.gst.return.line", "return_id", domain=[("part", "=", "gstr1")], readonly=True)
    gstr3b_line_ids = fields.One2many("floor.gst.return.line", "return_id", domain=[("part", "=", "gstr3b")], readonly=True)
    document_count = fields.Integer("Invoices and credit notes", readonly=True)
    taxable_total = fields.Monetary("Taxable value", readonly=True)
    tax_total = fields.Monetary("Tax", readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    warnings = fields.Text("To check before filing", readonly=True)
    gstr1_file = fields.Binary("GSTR-1 file", readonly=True, attachment=True)
    gstr1_filename = fields.Char(readonly=True)
    arn = fields.Char("Acknowledgement number", help="The ARN the GST portal gives when the return is filed.", tracking=True)

    _period_unique = models.Constraint("unique(company_id, date_from)", "There is already a return for this company and month.")

    @api.depends("date_from")
    def _compute_name(self):
        for rec in self:
            rec.name = "GST return %s" % rec.date_from.strftime("%B %Y") if rec.date_from else "GST return"

    @api.depends("date_from")
    def _compute_date_to(self):
        for rec in self:
            rec.date_to = rec.date_from and rec.date_from.replace(day=1) + relativedelta(months=1, days=-1)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("date_from"):
                vals["date_from"] = fields.Date.to_date(vals["date_from"]).replace(day=1)
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("date_from"):
            vals["date_from"] = fields.Date.to_date(vals["date_from"]).replace(day=1)
        return super().write(vals)

    # ---- reading invoices ---------------------------------------------------------------

    def _moves(self, move_types):
        self.ensure_one()
        return self.env["account.move"].search([
            ("company_id", "child_of", self.company_id.id), ("state", "=", "posted"),
            ("move_type", "in", move_types), ("date", ">=", self.date_from), ("date", "<=", self.date_to),
        ], order="date, name")

    def _line_amounts(self, move):
        """Per product line: section, taxable value and tax split, all positive, in company currency."""
        details = move._l10n_in_prepare_tax_details()
        per_line = details.get("tax_details_per_record", {})
        for line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            data = per_line.get(line, {})
            tax = move._get_l10n_in_tax_details_by_line_code(data.get("tax_details", {}))
            yield {
                "line": line,
                "section": line.l10n_in_gstr_section,
                "txval": abs(line.balance),
                "rt": _r(tax.get("igst_rate") or (tax.get("cgst_rate", 0.0) + tax.get("sgst_rate", 0.0))),
                "iamt": abs(tax.get("igst_amount", 0.0)), "camt": abs(tax.get("cgst_amount", 0.0)),
                "samt": abs(tax.get("sgst_amount", 0.0)),
                "csamt": abs(tax.get("cess_amount", 0.0)) + abs(tax.get("cess_non_advol_amount", 0.0)),
            }

    @staticmethod
    def _by_rate(rows):
        """GSTR-1 item list: one entry per tax rate."""
        rates = defaultdict(lambda: defaultdict(float))
        for row in rows:
            for key in ("txval", "iamt", "camt", "samt", "csamt"):
                rates[row["rt"]][key] += row[key]
        return [{"num": i, "itm_det": {"rt": rt, **{k: _r(v) for k, v in sums.items()}}}
                for i, (rt, sums) in enumerate(sorted(rates.items()), start=1)]

    # ---- building -----------------------------------------------------------------------

    def action_build(self):
        for rec in self:
            rec._build()
        return True

    def _build(self):
        self.ensure_one()
        company = self.company_id
        if not company.vat:
            raise UserError("Enter the company's GSTIN first (Settings, Companies).")
        own_state = company.state_id
        warnings = []
        b2b, cdnr = defaultdict(list), defaultdict(list)
        b2cl, exp = defaultdict(list), defaultdict(list)
        cdnur, b2cs = [], defaultdict(lambda: defaultdict(float))
        nil = defaultdict(lambda: defaultdict(float))
        hsn = {"b2b": defaultdict(lambda: defaultdict(float)), "b2c": defaultdict(lambda: defaultdict(float))}
        totals = defaultdict(lambda: defaultdict(float))  # table -> count / amounts
        moves = self._moves(("out_invoice", "out_refund"))

        def add_total(table, rows, documents=1):
            totals[table]["count"] += documents
            for row in rows:
                for key in ("txval", "iamt", "camt", "samt", "csamt"):
                    totals[table][key] += row[key]

        for move in moves:
            rows = list(self._line_amounts(move))
            refund = move.move_type == "out_refund"
            partner = move.commercial_partner_id
            pos = move.l10n_in_state_id.l10n_in_tin or own_state.l10n_in_tin or ""
            idt = (move.invoice_date or move.date).strftime("%d-%m-%Y")
            value = _r(abs(move.amount_total_signed))
            by_section = defaultdict(list)
            for row in rows:
                by_section[row["section"]].append(row)
            for section, srows in by_section.items():
                if not section:
                    warnings.append("%s: %d line(s) have no GST section and are not in the return." % (move.name, len(srows)))
                    continue
                if section in NOT_REPORTED:
                    warnings.append("%s: %s lines are not reported by this builder." % (move.name, section))
                    continue
                registered = section in B2B or section in CDNR
                if registered and not partner.vat:
                    warnings.append("%s: %s has no GSTIN, which a B2B invoice needs." % (move.name, partner.display_name))
                if section in B2B:
                    typ, rchrg = B2B[section]
                    b2b[partner.vat or ""].append({"inum": move.name, "idt": idt, "val": value, "pos": pos, "rchrg": rchrg, "inv_typ": typ, "itms": self._by_rate(srows)})
                    add_total("b2b", srows)
                elif section in CDNR:
                    typ, rchrg = CDNR[section]
                    cdnr[partner.vat or ""].append({"nt_num": move.name, "nt_dt": idt, "ntty": "C" if refund else "D", "val": value, "pos": pos, "rchrg": rchrg, "inv_typ": typ, "itms": self._by_rate(srows)})
                    add_total("cdnr", srows)
                elif section == "sale_b2cl":
                    b2cl[pos].append({"inum": move.name, "idt": idt, "val": value, "itms": self._by_rate(srows)})
                    add_total("b2cl", srows)
                elif section in CDNUR:
                    cdnur.append({"nt_num": move.name, "nt_dt": idt, "ntty": "C" if refund else "D", "typ": CDNUR[section], "val": value, "pos": pos, "itms": self._by_rate(srows)})
                    add_total("cdnur", srows)
                elif section in EXP:
                    exp[EXP[section]].append({"inum": move.name, "idt": idt, "val": value, "itms": [{"txval": i["itm_det"]["txval"], "rt": i["itm_det"]["rt"], "iamt": i["itm_det"]["iamt"], "csamt": i["itm_det"]["csamt"]} for i in self._by_rate(srows)]})
                    add_total("exp", srows)
                elif section == "sale_b2cs":
                    sign = -1 if refund else 1
                    for row in srows:
                        key = ("INTER" if row["iamt"] else "INTRA", pos, row["rt"])
                        for k in ("txval", "iamt", "camt", "samt", "csamt"):
                            b2cs[key][k] += sign * row[k]
                    add_total("b2cs", [{k: sign * row[k] for k in ("txval", "iamt", "camt", "samt", "csamt")} for row in srows])
                elif section in NIL:
                    inter = move.l10n_in_state_id and move.l10n_in_state_id != own_state
                    kind = ("INTR" if inter else "INTRA") + ("B2B" if partner.vat else "B2C")
                    sign = -1 if refund else 1
                    nil[kind][NIL[section]] += sign * sum(r["txval"] for r in srows)
                    totals["nil"]["count"] += 1
                    totals["nil"]["txval"] += sign * sum(r["txval"] for r in srows)
                # table 12
                side = "b2b" if registered or section in EXP or section in ("sale_cdnur_exp_wp", "sale_cdnur_exp_wop") else "b2c"
                sign = -1 if refund else 1
                for row in srows:
                    line = row["line"]
                    code = line.l10n_in_hsn_code or ""
                    if not code:
                        warnings.append("%s: '%s' has no HSN/SAC code." % (move.name, (line.name or line.product_id.display_name or "")[:40]))
                    service = move._l10n_in_is_service_hsn(code) if code else False
                    uqc = "NA" if service else ((line.product_uom_id.l10n_in_code or "OTH-OTHERS").split("-")[0] if "l10n_in_code" in line.product_uom_id._fields else "OTH")
                    bucket = hsn[side][(code, row["rt"], uqc)]
                    bucket["qty"] += 0 if service else sign * line.quantity
                    for k in ("txval", "iamt", "camt", "samt", "csamt"):
                        bucket[k] += sign * row[k]

        def hsn_rows(side):
            return [{"num": i, "hsn_sc": code, "uqc": uqc, "qty": _r(v["qty"]), "rt": rt, **{k: _r(v[k]) for k in ("txval", "iamt", "camt", "samt", "csamt")}}
                    for i, ((code, rt, uqc), v) in enumerate(sorted(hsn[side].items()), start=1)]
        for side in ("b2b", "b2c"):
            for v in hsn[side].values():
                totals["hsn"]["count"] += 1
                for k in ("txval", "iamt", "camt", "samt", "csamt"):
                    totals["hsn"][k] += v[k]

        def doc_range(found, number, cancelled):
            if not found and not cancelled:
                return None
            names = sorted((found | cancelled).mapped("name"))
            return {"doc_num": number, "docs": [{"num": 1, "from": names[0], "to": names[-1], "totnum": len(names), "cancel": len(cancelled), "net_issue": len(names) - len(cancelled)}]}
        cancelled = self.env["account.move"].search([("company_id", "child_of", company.id), ("state", "=", "cancel"), ("move_type", "in", ("out_invoice", "out_refund")), ("date", ">=", self.date_from), ("date", "<=", self.date_to), ("name", "not in", (False, "/"))])
        docs = [d for d in (
            doc_range(moves.filtered(lambda m: m.move_type == "out_invoice"), 1, cancelled.filtered(lambda m: m.move_type == "out_invoice")),
            doc_range(moves.filtered(lambda m: m.move_type == "out_refund"), 5, cancelled.filtered(lambda m: m.move_type == "out_refund")),
        ) if d]

        payload = {"gstin": company.vat, "fp": self.date_from.strftime("%m%Y"), "version": "GST3.2.1", "hash": "hash"}
        if b2b:
            payload["b2b"] = [{"ctin": ctin, "inv": inv} for ctin, inv in sorted(b2b.items())]
        if b2cl:
            payload["b2cl"] = [{"pos": pos, "inv": inv} for pos, inv in sorted(b2cl.items())]
        if b2cs:
            payload["b2cs"] = [{"sply_ty": ty, "pos": pos, "typ": "OE", "rt": rt, **{k: _r(v[k]) for k in ("txval", "iamt", "camt", "samt", "csamt")}} for (ty, pos, rt), v in sorted(b2cs.items())]
        if exp:
            payload["exp"] = [{"exp_typ": typ, "inv": inv} for typ, inv in sorted(exp.items())]
        if cdnr:
            payload["cdnr"] = [{"ctin": ctin, "nt": nt} for ctin, nt in sorted(cdnr.items())]
        if cdnur:
            payload["cdnur"] = cdnur
        if nil:
            payload["nil"] = {"inv": [{"sply_ty": kind, "nil_amt": _r(v["nil_amt"]), "expt_amt": _r(v["expt_amt"]), "ngsup_amt": _r(v["ngsup_amt"])} for kind, v in sorted(nil.items())]}
        if hsn["b2b"] or hsn["b2c"]:
            payload["hsn"] = {"hsn_b2b": hsn_rows("b2b"), "hsn_b2c": hsn_rows("b2c")}
        if docs:
            payload["doc_issue"] = {"doc_det": docs}

        lines = []
        for code, label in TABLES:
            t = totals.get(code)
            if t:
                lines.append({"part": "gstr1", "code": code, "name": label, "count": int(t["count"]), "taxable": _r(t["txval"]), "igst": _r(t["iamt"]), "cgst": _r(t["camt"]), "sgst": _r(t["samt"]), "cess": _r(t["csamt"])})
        lines += self._gstr3b_lines(totals, warnings)

        outward = [t for code, t in totals.items() if code != "hsn"]
        credit = sum(t[k] for code, t in totals.items() if code in ("cdnr", "cdnur") for k in ("txval",))
        self.line_ids.unlink()
        self.write({
            "line_ids": [(0, 0, vals) for vals in lines],
            "document_count": len(moves),
            "taxable_total": _r(sum(t["txval"] for t in outward) - 2 * credit),
            "tax_total": _r(sum(t[k] for code, t in totals.items() if code not in ("hsn", "cdnr", "cdnur") for k in ("iamt", "camt", "samt", "csamt"))
                            - sum(t[k] for code, t in totals.items() if code in ("cdnr", "cdnur") for k in ("iamt", "camt", "samt", "csamt"))),
            "warnings": "\n".join(dict.fromkeys(warnings)) or False,
            "gstr1_file": base64.b64encode(json.dumps(payload, indent=1).encode()).decode(),
            "gstr1_filename": "GSTR1_%s_%s.json" % (company.vat, self.date_from.strftime("%m%Y")),
            "built_at": fields.Datetime.now(),
            "state": "built" if self.state != "filed" else "filed",
        })

    def _gstr3b_lines(self, totals, warnings):
        """GSTR-3B summary: outward tax from the GSTR-1 tables, input credit from posted vendor bills."""
        def table(codes, sign=1):
            out = defaultdict(float)
            for code in codes:
                for k in ("txval", "iamt", "camt", "samt", "csamt"):
                    out[k] += sign * totals.get(code, {}).get(k, 0.0)
            return out
        taxed = table(("b2b", "b2cl", "b2cs"))
        notes = table(("cdnr", "cdnur"))
        for k in taxed:
            taxed[k] -= notes[k]
        zero = table(("exp",))
        nil = table(("nil",))
        itc, rcm = defaultdict(float), defaultdict(float)
        for move in self._moves(("in_invoice", "in_refund")):
            sign = -1 if move.move_type == "in_refund" else 1
            for row in self._line_amounts(move):
                target = itc if row["section"] in ITC else rcm if row["section"] in ITC_RCM else None
                if target is None:
                    continue
                for k in ("txval", "iamt", "camt", "samt", "csamt"):
                    target[k] += sign * row[k]

        def line(code, name, t):
            return {"part": "gstr3b", "code": code, "name": name, "count": 0, "taxable": _r(t["txval"]), "igst": _r(t["iamt"]), "cgst": _r(t["camt"]), "sgst": _r(t["samt"]), "cess": _r(t["csamt"])}
        net = {k: taxed[k] + rcm[k] - itc[k] - rcm[k] for k in ("iamt", "camt", "samt", "csamt")}
        net["txval"] = 0.0
        return [
            line("3.1a", "3.1(a) Outward taxable supplies", taxed),
            line("3.1b", "3.1(b) Zero-rated supplies (exports)", zero),
            line("3.1c", "3.1(c) Nil rated and exempt", nil),
            line("3.1d", "3.1(d) Inward supplies under reverse charge", rcm),
            line("4A", "4(A) Input credit available (bills in Floor)", {k: itc[k] + rcm[k] for k in ("txval", "iamt", "camt", "samt", "csamt")}),
            line("net", "Tax after credit, before the credit ledger", net),
        ]

    def action_mark_filed(self):
        for rec in self:
            if rec.state != "built":
                raise UserError("Build the return before marking it filed.")
            rec.state = "filed"
        return True

    def action_reopen(self):
        self.write({"state": "built"})
        return True


class FloorGstReturnLine(models.Model):
    _name = "floor.gst.return.line"
    _description = "GST return table total"
    _order = "part, id"

    return_id = fields.Many2one("floor.gst.return", required=True, ondelete="cascade", index=True)
    part = fields.Selection([("gstr1", "GSTR-1"), ("gstr3b", "GSTR-3B")], required=True)
    code = fields.Char()
    name = fields.Char("Table")
    count = fields.Integer("Documents")
    currency_id = fields.Many2one(related="return_id.currency_id")
    taxable = fields.Monetary("Taxable value")
    igst = fields.Monetary("IGST")
    cgst = fields.Monetary("CGST")
    sgst = fields.Monetary("SGST")
    cess = fields.Monetary("Cess")
