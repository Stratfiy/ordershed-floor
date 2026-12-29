# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Every chat, every message, every prepared action, and the queue of things a person should check."""
import hashlib
import hmac
import json
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import email_normalize

CODE_MINUTES = 10
CODE_TRIES = 5
CODES_PER_CHAT = 3
CODES_PER_EMAIL_HOUR = 5


class AkbarChat(models.Model):
    _name = "akbar.chat"
    _description = "Decibyl chat"
    _order = "last_on desc, id desc"

    name = fields.Char(compute="_compute_name")
    token = fields.Char(required=True, index=True, copy=False, groups="base.group_system")
    channel = fields.Selection([("website", "Website"), ("portal", "Portal"), ("floor", "Inside Floor")], required=True)
    user_id = fields.Many2one("res.users", "Signed in as", index=True)
    partner_id = fields.Many2one("res.partner", "Person", help="Known only after signing in or entering an emailed code.")
    email = fields.Char("Checked email", index=True)
    page = fields.Char("Started on page")
    last_on = fields.Datetime(default=fields.Datetime.now, index=True)
    message_ids = fields.One2many("akbar.message", "chat_id", "Messages")
    action_ids = fields.One2many("akbar.action", "chat_id", "Prepared actions")
    message_count = fields.Integer(compute="_compute_counts")
    last_text = fields.Char("Last question", compute="_compute_counts")

    review = fields.Selection(
        [("none", "Nothing to check"), ("check", "To check"), ("fixed", "Fixed")], default="none", required=True, index=True)
    review_reason = fields.Char("Why it needs checking")
    review_note = fields.Text("What we changed")
    reviewer_id = fields.Many2one("res.users", readonly=True)

    # one-time email code
    code_email = fields.Char(groups="base.group_system")
    code_hash = fields.Char(groups="base.group_system")
    code_until = fields.Datetime(groups="base.group_system")
    code_tries = fields.Integer(groups="base.group_system")
    code_sent = fields.Integer(groups="base.group_system")
    code_sent_on = fields.Datetime(groups="base.group_system")

    def _compute_name(self):
        for chat in self:
            who = chat.partner_id.name or chat.user_id.name or chat.email or "Visitor"
            chat.name = "%s, chat %s" % (who, chat.id or "new")

    @api.depends("message_ids")
    def _compute_counts(self):
        for chat in self:
            asked = chat.message_ids.filtered(lambda m: m.author == "person")
            chat.message_count = len(chat.message_ids)
            chat.last_text = (asked[-1:].body or "")[:120]

    # ------------------------------------------------------------ opening
    @api.model
    def _start(self, channel, user=None, page=""):
        vals = {"token": secrets.token_urlsafe(32), "channel": channel, "page": (page or "")[:200]}
        if user:
            vals.update(user_id=user.id, partner_id=user.partner_id.id, email=email_normalize(user.email or "") or False)
        return self.sudo().create(vals)

    @api.model
    def _by_token(self, token, user=None):
        """The chat this browser holds the key to. A signed-in person's chat opens only for that person."""
        if not isinstance(token, str) or len(token) < 40:
            return self.browse()
        chat = self.sudo().search([("token", "=", token)], limit=1)
        return chat if chat.user_id == (user or self.env["res.users"]) else self.browse()

    # ------------------------------------------------------------ who is this
    def _is_staff(self):
        self.ensure_one()
        return self.channel == "floor" and bool(self.user_id) and self.user_id._is_internal()

    def _audiences(self):
        return ("all", "staff") if self._is_staff() else ("all", "buyer", "supplier")

    # ------------------------------------------------------------ writing
    def _add(self, author, body, **vals):
        self.ensure_one()
        cards = vals.pop("cards", None)
        log = vals.pop("tool_log", None)
        self.sudo().last_on = fields.Datetime.now()
        return self.env["akbar.message"].sudo().create(dict(
            vals, chat_id=self.id, author=author, body=(body or "")[:12000],
            cards=json.dumps(cards, default=str) if cards else False,
            tool_log=json.dumps(log, default=str, ensure_ascii=False)[:60000] if log else False))

    def _flag(self, reason):
        """Put the chat in the review queue. A fixed chat comes back if something new goes wrong."""
        for chat in self.sudo():
            old = chat.review_reason or ""
            reasons = [r for r in old.split("; ") if r] if chat.review == "check" else []
            if reason not in reasons:
                reasons.append(reason)
            chat.write({"review": "check", "review_reason": "; ".join(reasons)[:500]})

    def action_fixed(self):
        self.write({"review": "fixed", "reviewer_id": self.env.uid})

    def action_write_answer(self):
        """Open a new answer, filled with what the person asked, so Decibyl knows it next time."""
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "akbar.answer", "view_mode": "form", "target": "new",
                "context": {"default_name": self.last_text, "default_audience": "staff" if self.channel == "floor" else "all"}}

    # ------------------------------------------------------------ one-time code
    def _hash(self, code):
        return hashlib.sha256(("%s:%s" % (self.token, code)).encode()).hexdigest()

    def _code_send(self, email):
        """Email a six-digit code. The answer is the same whether or not we know the address."""
        self.ensure_one()
        email = email_normalize(email or "")
        if not email:
            return "That email address does not look right."
        now = fields.Datetime.now()
        recent = self.sudo().search_count([("code_email", "=", email), ("code_sent_on", ">", now - timedelta(hours=1))])
        if self.code_sent >= CODES_PER_CHAT or recent >= CODES_PER_EMAIL_HOUR:
            return "Too many codes were sent. Please try again in an hour, or email us."
        code = "%06d" % secrets.randbelow(10 ** 6)
        self.write({"code_email": email, "code_hash": self._hash(code), "code_until": now + timedelta(minutes=CODE_MINUTES),
                    "code_tries": 0, "code_sent": self.code_sent + 1, "code_sent_on": now})
        self.env["akbar.brain"]._mail(
            email, "%s is your OrderShed code" % code,
            "<p>Hello,</p><p>Your code for the OrderShed chat is <b style=\"font-size:20px;letter-spacing:3px\">%s</b>.</p>"
            "<p>It works for %d minutes. If you did not ask for it, you can ignore this email. "
            "Our team will never ask you for this code.</p>" % (code, CODE_MINUTES))
        return None

    def _code_check(self, code):
        self.ensure_one()
        if not self.code_hash or not self.code_until or self.code_until < fields.Datetime.now():
            return "That code has expired. Please ask for a new one."
        if self.code_tries >= CODE_TRIES:
            return "Too many tries. Please ask for a new code."
        self.code_tries += 1
        if not hmac.compare_digest(self.code_hash, self._hash("".join(c for c in str(code or "") if c.isdigit()))):
            return "That code is not right. Please check the email and try again."
        email = self.code_email
        self.write({"email": email, "partner_id": self._partner_for(email).id, "code_hash": False})
        return None

    @api.model
    def _partner_for(self, email):
        """The contact with exactly this email; one with a login is preferred, then the company itself."""
        found = self.env["res.partner"].sudo().search([("email_normalized", "=", email)], order="id")
        return (found.filtered(lambda p: p.user_ids.filtered("active")) or found.filtered("is_company") or found)[:1]

    # ------------------------------------------------------------ keeping time
    @api.model
    def _delete_old(self):
        days = self.env["akbar.brain"]._number("floor_akbar.keep_days", 365)
        if days > 0:
            self.sudo().search([("last_on", "<", fields.Datetime.now() - timedelta(days=days))], limit=2000).unlink()

    def unlink(self):
        self.env["ir.attachment"].sudo().search([("res_model", "=", "akbar.chat"), ("res_id", "in", self.ids)]).unlink()
        return super().unlink()

    def _files(self):
        self.ensure_one()
        return self.env["ir.attachment"].sudo().search(
            [("res_model", "=", "akbar.chat"), ("res_id", "=", self.id)], order="id")

    def _transcript(self, limit=30):
        self.ensure_one()
        who = {"person": "Person", "akbar": "Decibyl", "note": "Note"}
        return "\n".join("%s: %s" % (who[m.author], m.body) for m in self.message_ids[-limit:] if m.body)


class AkbarMessage(models.Model):
    _name = "akbar.message"
    _description = "Decibyl message"
    _order = "id"

    chat_id = fields.Many2one("akbar.chat", required=True, ondelete="cascade", index=True)
    author = fields.Selection([("person", "Person"), ("akbar", "Decibyl"), ("note", "Note")], required=True)
    body = fields.Text()
    cards = fields.Text(help="What was shown under the message, as data.")
    tool_log = fields.Text("What it looked up")
    model = fields.Char("AI model")
    tokens = fields.Integer("AI tokens used")
    ms = fields.Integer("Took (ms)")
    error = fields.Text()
    rating = fields.Selection([("up", "Helpful"), ("down", "Not helpful")])
    rating_note = fields.Char("What was wrong")


class AkbarAction(models.Model):
    _name = "akbar.action"
    _description = "Something Decibyl prepared for a person to confirm"
    _order = "id desc"

    chat_id = fields.Many2one("akbar.chat", required=True, ondelete="cascade", index=True)
    kind = fields.Char(required=True)
    summary = fields.Text("What the person saw")
    values_json = fields.Text(required=True)
    state = fields.Selection(
        [("waiting", "Waiting for Confirm"), ("done", "Done"), ("cancelled", "Cancelled"), ("failed", "Failed")],
        default="waiting", required=True, index=True)
    result = fields.Text()
    done_on = fields.Datetime()
