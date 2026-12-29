# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Supplier verification, section by section. Floor checks what it can by itself (GSTIN and PAN arithmetic, names, duplicates);
a person looks at each section, passes it or says what to fix. The bank account can only be paid after a person confirmed it."""
import re
from difflib import SequenceMatcher

from markupsafe import escape

from odoo import api, fields, models
from odoo.exceptions import UserError

SECTIONS = [
    ("business", "Business details", "GSTIN, PAN and address"),
    ("work", "What you do", "Processes, machines and catalogue"),
    ("bank", "Bank account", "Where we send your payouts"),
    ("documents", "Documents", "GST certificate, PAN card and cancelled cheque"),
    ("agreement", "Agreement", "Confidentiality and supply terms"),
]
ABROAD = {"business": "Registration and address", "documents": "Company registration and bank proof"}
STATES = [("todo", "To fill"), ("sent", "Filled"), ("ok", "Verified"), ("fix", "Needs a change")]
TYPES = [("proprietor", "Sole proprietor"), ("partnership", "Partnership"), ("llp", "LLP"), ("private", "Private limited company"),
         ("public", "Public limited company"), ("other", "Trust, society or other")]
PAN_LETTER = {"proprietor": "P", "partnership": "F", "llp": "F", "private": "C", "public": "C"}
DOCS = [("gst", "GST certificate"), ("pan", "PAN card"), ("cheque", "Cancelled cheque"), ("udyam", "Udyam certificate"),
        ("iso", "ISO or other quality certificate"), ("registration", "Company registration"), ("other", "Other")]
GST_STATES = {"01": "JK", "02": "HP", "03": "PB", "04": "CH", "05": "UK", "06": "HR", "07": "DL", "08": "RJ", "09": "UP", "10": "BR", "11": "SK", "12": "AR", "13": "NL",
              "14": "MN", "15": "MZ", "16": "TR", "17": "ML", "18": "AS", "19": "WB", "20": "JH", "21": "OR", "22": "CG", "23": "MP", "24": "GJ", "26": "DN", "27": "MH",
              "29": "KA", "30": "GA", "31": "LD", "32": "KL", "33": "TN", "34": "PY", "35": "AN", "36": "TS", "37": "AP", "38": "LA", "97": "", "99": ""}
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TERMS_VERSION = "1"


def gstin_ok(value):
    """Shape and check digit of a GSTIN. A typing mistake fails here; a made-up but well-formed number does not."""
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", value or "") or value[:2] not in GST_STATES:
        return False
    total = 0
    for n, c in enumerate(value[:14]):
        product = CHARS.index(c) * (2 if n % 2 else 1)
        total += product // 36 + product % 36
    return CHARS[(36 - total % 36) % 36] == value[14]


def alike(one, two):
    """Do two company names look the same, ignoring Pvt, Ltd and punctuation?"""
    def plain(name):
        words = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower().replace("&", " and ")).split()
        return " ".join(w for w in words if w not in ("m", "s", "pvt", "private", "ltd", "limited", "llp", "the", "and", "co", "company"))
    one, two = plain(one), plain(two)
    return bool(one and two) and SequenceMatcher(None, one, two).ratio() >= 0.8


class VendorCheck(models.Model):
    _name = "os.vendor.check"
    _description = "Supplier verification"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "submitted_on desc, id desc"
    _rec_name = "shop_id"

    shop_id = fields.Many2one("res.partner", "Supplier", required=True, ondelete="cascade", index=True)
    state = fields.Selection([("draft", "Filling in"), ("submitted", "To check"), ("changes", "Waiting for the supplier"), ("verified", "Verified")],
                             default="draft", required=True, tracking=True, index=True)
    submitted_on = fields.Datetime(readonly=True)
    verified_on = fields.Datetime(readonly=True)
    verified_by = fields.Many2one("res.users", readonly=True)
    section_ids = fields.One2many("os.vendor.section", "check_id", "Sections")
    # business
    legal_name = fields.Char("Legal name")
    kind = fields.Selection(TYPES, "Business type")
    in_india = fields.Boolean(compute="_compute_in_india")
    no_gst = fields.Boolean("Not registered for GST")
    gstin = fields.Char("GSTIN")
    pan = fields.Char("PAN")
    udyam = fields.Char("Udyam number")
    size = fields.Selection([("micro", "Micro"), ("small", "Small"), ("medium", "Medium")], "MSME size")
    # agreement
    agreed_on = fields.Datetime(readonly=True)
    agreed_by = fields.Char(readonly=True)
    agreed_ip = fields.Char("From address", readonly=True)
    agreed_version = fields.Char(readonly=True)
    doc_ids = fields.One2many("os.vendor.doc", "check_id", "Documents")
    bank_id = fields.Many2one("res.partner.bank", compute="_compute_bank", string="Bank account")
    bank_ok = fields.Boolean(compute="_compute_bank", string="May be paid")
    signals = fields.Text("What Floor checked", compute="_compute_signals")
    machine_ids = fields.One2many(related="shop_id.os_machine_ids", string="Machines", readonly=False)
    process_ids = fields.Many2many(related="shop_id.os_process_ids", string="Processes", readonly=False)

    _one = models.Constraint("UNIQUE(shop_id)", "A supplier is verified once.")

    @api.model_create_multi
    def create(self, vals_list):
        checks = super().create(vals_list)
        for check in checks:
            check.section_ids = [(0, 0, {"key": k}) for k, _l, _h in SECTIONS]
        return checks

    @api.depends("shop_id.country_id")
    def _compute_in_india(self):
        for c in self:
            c.in_india = c.shop_id.country_id.code in ("IN", False)

    @api.depends("shop_id.bank_ids.allow_out_payment")
    def _compute_bank(self):
        for c in self:
            c.bank_id = c.shop_id.sudo().bank_ids[:1]
            c.bank_ok = c.bank_id.allow_out_payment

    def _section(self, key):
        return self.section_ids.filtered(lambda s: s.key == key)

    # ------------------------------------------------------------ what the machine can check
    def _signals(self):
        """[(ok, text)]. True: fine, False: look at this, None: only a person can check it."""
        self.ensure_one()
        c, out = self.sudo(), []
        if c.in_india:
            if c.gstin:
                good = gstin_ok(c.gstin)
                out.append((good, "GSTIN %s %s" % (c.gstin, "is well formed, check digit right" if good else "is not a valid number")))
                out.append((c.gstin[2:12] == c.pan, "PAN inside the GSTIN %s the PAN given" % ("matches" if c.gstin[2:12] == c.pan else "differs from")))
                state = GST_STATES.get(c.gstin[:2])
                if state and c.shop_id.state_id:
                    same = c.shop_id.state_id.code == state
                    out.append((same, "GSTIN state %s the address" % ("matches" if same else "differs from")))
                twins = self.sudo().search([("gstin", "=", c.gstin), ("id", "!=", c.id)]).shop_id
                if twins:
                    out.append((False, "The same GSTIN is used by %s" % ", ".join(twins.mapped("name"))))
                out.append((None, "Open the GSTIN on gst.gov.in: is it active, in this name?"))
            elif c.no_gst:
                out.append((False, "Says it is not registered for GST"))
            if c.pan and c.kind in PAN_LETTER:
                fits = c.pan[3:4] == PAN_LETTER[c.kind]
                out.append((fits, "PAN type %s the business type" % ("fits" if fits else "does not fit")))
        else:
            out.append((None, "Overseas supplier: check the registration by documents"))
        bank = c.bank_id
        if bank:
            same = alike(bank.holder_name, c.legal_name or c.shop_id.name)
            out.append((same, "Account holder \"%s\" %s the business name" % (bank.holder_name or "", "matches" if same else "differs from")))
            others = self.env["res.partner.bank"].sudo().search([("sanitized_account_number", "=", bank.sanitized_account_number), ("partner_id", "!=", c.shop_id.id)]).partner_id
            if others:
                out.append((False, "The same bank account is used by %s" % ", ".join(others.mapped("name"))))
            out.append((True, "Bank account confirmed by a person") if bank.allow_out_payment else (None, "Confirm the bank account by phone, on a number you found yourself"))
        return out

    @api.depends("gstin", "pan", "kind", "legal_name", "no_gst", "shop_id.state_id", "shop_id.bank_ids.allow_out_payment", "shop_id.bank_ids.holder_name", "shop_id.bank_ids.account_number")
    def _compute_signals(self):
        for c in self:
            c.signals = "\n".join("%s %s" % ({True: "✓", False: "⚠", None: "☎"}[ok], text) for ok, text in c._signals())

    # ------------------------------------------------------------ the supplier fills it in
    def _filled(self, key):
        """Mark a section as filled. A verified supplier who changes something is looked at again."""
        self.ensure_one()
        self._section(key).write({"state": "sent", "note": False})
        if self.state == "verified":
            self.write({"state": "submitted", "submitted_on": fields.Datetime.now()})
            self._tell_team("changed %s" % dict((k, l.lower()) for k, l, _h in SECTIONS)[key])
        elif self.state == "changes" and not self.section_ids.filtered(lambda s: s.state in ("todo", "fix")):
            self._submit()

    def _missing(self):
        return [dict((k, l) for k, l, _h in SECTIONS)[s.key] for s in self.section_ids if s.state in ("todo", "fix")]

    def _submit(self):
        self.ensure_one()
        if self._missing():
            raise UserError("Please finish first: %s." % ", ".join(self._missing()))
        self.write({"state": "submitted", "submitted_on": fields.Datetime.now()})
        self._tell_team("sent its details for verification")

    def _tell_team(self, what):
        self.activity_schedule("mail.mail_activity_data_todo", user_id=self.env["os.vendor.check"]._reviewer().id, summary="Verify %s" % self.shop_id.name,
                               note="%s %s." % (self.shop_id.name, what))
        to = self.env["akbar.brain"]._team_email()
        if to:
            self.env["akbar.brain"]._mail(to, "Supplier to verify: %s" % self.shop_id.name, "<p>%s %s.</p><p><a href=\"%s/odoo/os.vendor.check/%d\">Open in Floor</a></p>" % (
                escape(self.shop_id.name), what, self.get_base_url(), self.id))

    @api.model
    def _reviewer(self):
        return self.env.ref("base.user_admin")

    # ------------------------------------------------------------ our side
    def _need_purchase(self):
        if not self.env.user.has_group("purchase.group_purchase_user"):
            raise UserError("Only the purchase team can verify suppliers.")

    def action_confirm_bank(self):
        """The person called the supplier and compared the account. Only accounts people may do this (Odoo checks it too)."""
        self.ensure_one()
        bank = self.bank_id
        if not bank:
            raise UserError("The supplier has not given a bank account yet.")
        if not self.env.user.has_group("account.group_validate_bank_account"):
            raise UserError("Only a person who may validate bank accounts can do this.")
        bank.with_user(self.env.user).allow_out_payment = True
        self._section("bank").action_ok()
        self.message_post(body="%s confirmed the bank account ending %s." % (self.env.user.name, (bank.account_number or "")[-4:]))

    def action_send_back(self):
        """Tell the supplier what to fix, in one email."""
        self.ensure_one()
        self._need_purchase()
        fix = self.section_ids.filtered(lambda s: s.state == "fix")
        if not fix:
            raise UserError("Mark at least one section as \"Needs a change\" and say why.")
        if fix.filtered(lambda s: not s.note):
            raise UserError("Write what to change in each section you send back.")
        self.state = "changes"
        self.activity_ids.unlink()
        self.shop_id._os_tell("A small change is needed", "<p>We looked at your details. Please change:</p><ul>%s</ul>" % "".join(
            "<li><b>%s</b>: %s</li>" % (s._label(), self.shop_id._os_safe(s.note)) for s in fix), "/my/supplier/verify", "Open my details")

    def action_verify(self):
        self.ensure_one()
        self._need_purchase()
        waiting = self.section_ids.filtered(lambda s: s.state != "ok")
        if waiting:
            raise UserError("Pass every section first. Still open: %s." % ", ".join(s._label() for s in waiting))
        first = not self.verified_on
        self.write({"state": "verified", "verified_on": fields.Datetime.now(), "verified_by": self.env.user.id})
        self.activity_ids.unlink()
        if (self.shop_id.os_trust or "new") == "new":
            self.shop_id.os_trust = "verified"
        if first:
            self.shop_id._os_tell("You are verified", "<p>Your details are verified. You can now quote every job that fits your shop, sell from your catalogue and receive orders.</p>",
                                     "/my/supplier", "Open OrderShed")


class VendorSection(models.Model):
    _name = "os.vendor.section"
    _description = "Verification section"
    _order = "id"

    check_id = fields.Many2one("os.vendor.check", required=True, ondelete="cascade", index=True)
    key = fields.Selection([(k, l) for k, l, _h in SECTIONS], "Section", required=True, readonly=True)
    state = fields.Selection(STATES, default="todo", required=True)
    note = fields.Char("What to change")

    def _label(self):
        return dict(self._fields["key"].selection)[self.key]

    def action_ok(self):
        for s in self:
            if s.state == "todo":
                raise UserError("%s is not filled in yet." % s._label())
            if s.key == "bank" and not s.check_id.bank_ok:
                raise UserError("Confirm the bank account by phone first, with the button above.")
            s.write({"state": "ok", "note": False})

    def action_fix(self):
        self.write({"state": "fix"})


class VendorDoc(models.Model):
    _name = "os.vendor.doc"
    _description = "Supplier document"
    _order = "kind, id desc"

    check_id = fields.Many2one("os.vendor.check", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(DOCS, required=True)
    name = fields.Char("File name", required=True)
    file = fields.Binary(attachment=True, required=True)
    expires_on = fields.Date("Valid until")


class ResPartner(models.Model):
    _inherit = "res.partner"

    os_check_ids = fields.One2many("os.vendor.check", "shop_id", "Verification")

    def _os_check(self):
        """This supplier's verification, made when missing."""
        self.ensure_one()
        company = self.commercial_partner_id.sudo()
        return company.os_check_ids[:1] or self.env["os.vendor.check"].sudo().create({"shop_id": company.id, "legal_name": company.name, "gstin": company.vat or False})

    def _os_verified(self):
        """May receive orders: verified once, and nothing is sent back since."""
        company = self.commercial_partner_id.sudo()
        return bool(company.os_check_ids[:1].verified_on) or company.os_trust in ("verified", "trusted")

    @api.model
    def _os_safe(self, text):
        return escape(text or "")

    def _os_tell(self, subject, body, path, button):
        """One email to the supplier with one button."""
        self.ensure_one()
        if self.email:
            self.env["akbar.brain"]._mail(self.email, subject, "<p>Hello,</p>%s<p><a href=\"%s%s\">%s</a></p>" % (body, self.get_base_url(), path, button))
