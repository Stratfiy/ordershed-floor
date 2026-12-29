# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Decibyl's doors.

    POST /site/v1/akbar   ordershed.com, through the website's /api/floor/ rewrite. Always a visitor.
    POST /akbar/v1        Floor's own pages. The person is whoever is signed in.
    GET  /akbar/v1/review counts and links for the daily check by the Agent-AKBAR repo (API key of a reviewer).

JSON in, JSON out. A chat is opened with a random key only that browser holds. `op` is one of:
open, say, do, form, confirm, rate, email, code.
"""
import base64
import binascii
import json
import logging
import time
from collections import defaultdict, deque

from odoo import fields, http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)

PER_HOUR = 120
OPENS_PER_HOUR = 20
MAX_BODY = 5 * 1024 * 1024
MAX_FILE = 3 * 1024 * 1024
MAX_FILES = 5
FILE_TYPES = ("pdf", "png", "jpg", "jpeg", "webp", "step", "stp", "iges", "igs", "dxf", "dwg", "stl", "xlsx", "xls", "csv", "zip")
_hits = defaultdict(deque)  # per worker process; a brake on floods, not an exact count


def _reply(payload, status=200):
    return request.make_response(json.dumps(payload, default=str), status=status, headers=[
        ("Content-Type", "application/json"), ("Cache-Control", "no-store")])


def _fail(message, status=400):
    return _reply({"ok": False, "error": message}, status)


def _too_many(bucket, limit):
    # The website's rewrite passes the visitor's own address first in X-Forwarded-For.
    ip = (request.httprequest.headers.get("X-Forwarded-For") or request.httprequest.remote_addr or "?").split(",")[0].strip()
    now, hits = time.time(), _hits[(bucket, ip)]
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= limit:
        return True
    hits.append(now)
    return False


def _shape(message):
    """One saved message as the chat window shows it."""
    return {"id": message.id, "from": message.author, "text": message.body or "",
            "cards": json.loads(message.cards) if message.cards else [], "rating": message.rating or None}


class Akbar(http.Controller):

    @http.route("/site/v1/akbar", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def site(self):
        # The website never shares a Floor login: everyone here is a visitor until an emailed code says otherwise.
        return self._handle("website", request.env["res.users"])

    @http.route("/akbar/v1", type="http", auth="public", methods=["POST"], csrf=False)
    def floor(self):
        user = request.env.user
        if user._is_public():
            return self._handle("portal", request.env["res.users"])
        return self._handle("floor" if user._is_internal() else "portal", user)

    @http.route("/akbar/v1/review", type="http", auth="bearer", bearer_scope="rpc", methods=["GET"], csrf=False,
                readonly=True, save_session=False)
    def review(self):
        """What to look at today. No names and no chat text leave Floor: only counts, reasons and links."""
        Chat = request.env["akbar.chat"]
        if not Chat.has_access("read"):
            return _fail("This key's user is not a Decibyl reviewer.", 403)
        since = fields.Datetime.subtract(fields.Datetime.now(), days=1)
        waiting = Chat.search([("review", "=", "check")], limit=50)
        Message = request.env["akbar.message"]
        day = [("create_date", ">", since)]
        base = request.env["ir.config_parameter"].sudo().get_str("web.base.url")
        return _reply({
            "ok": True, "to_check": Chat.search_count([("review", "=", "check")]),
            "last_day": {
                "chats": Chat.search_count([("create_date", ">", since)]),
                "questions": Message.search_count(day + [("author", "=", "person")]),
                "errors": Message.search_count(day + [("error", "!=", False)]),
                "not_helpful": Message.search_count(day + [("rating", "=", "down")]),
                "confirmed": request.env["akbar.action"].search_count([("state", "=", "done"), ("done_on", ">", since)]),
                "failed": request.env["akbar.action"].search_count([("state", "=", "failed"), ("create_date", ">", since)]),
            },
            # the question itself can hold a name or number, so only the kind of reason is sent
            "chats": [{"id": c.id, "where": c.channel, "last": c.last_on.isoformat(), "url": "%s/odoo/akbar.chat/%s" % (base, c.id),
                       "why": sorted({r.split(":")[0].split(" on ")[0] for r in (c.review_reason or "").split("; ") if r})} for c in waiting]})

    def _handle(self, channel, user):
        # Only a page of ours can send this content type with a login cookie: browsers ask first across sites.
        if request.httprequest.mimetype != "application/json":
            return _fail("Send JSON.", 415)
        if (request.httprequest.content_length or 0) > MAX_BODY:
            return _fail("That is too large to send here.", 413)
        try:
            data = json.loads(request.httprequest.get_data() or b"")
        except ValueError:
            return _fail("Send JSON.")
        if not isinstance(data, dict):
            return _fail("Send JSON.")
        Brain = request.env["akbar.brain"]
        if not Brain._on("floor_akbar.on") or (channel != "floor" and not Brain._on("floor_akbar.public")):
            return _reply({"ok": False, "off": True})
        if _too_many("all", PER_HOUR):
            return _fail("That's a lot of messages. Please try again in a while.", 429)
        op = data.get("op")
        if op not in ("open", "say", "do", "form", "confirm", "rate", "email", "code"):
            return _fail("Unknown request.")
        Chat = request.env["akbar.chat"]
        chat = Chat._by_token(data.get("token"), user)
        if op == "open":
            return self._open(Brain, Chat, chat, channel, user, data)
        if not chat:
            return _reply({"ok": False, "gone": True, "error": "This chat has ended. Please start a new one."})
        if channel == "floor" and isinstance(data.get("page"), str):
            chat.page = data["page"][:200]  # so "this order" means the one on the screen
        try:
            return getattr(self, "_op_" + op)(Brain, chat, data)
        except UserError as exc:
            return _fail(str(exc))

    def _open(self, Brain, Chat, chat, channel, user, data):
        page = data.get("page") if isinstance(data.get("page"), str) else ""
        if chat:
            messages = chat.message_ids.filtered(lambda m: m.author != "note")[-40:]
            return _reply({"ok": True, "token": chat.token, "messages": [_shape(m) for m in messages]})
        if not data.get("start"):  # the page only asks whether Decibyl is on; nothing is stored yet
            return _reply({"ok": True, "token": None, "messages": []})
        if _too_many("open", OPENS_PER_HOUR):
            return _fail("Too many new chats. Please try again in a while.", 429)
        chat = Chat._start(channel, user or None, page)
        text, cards = Brain._hello(chat)
        first = chat._add("akbar", text, cards=cards + [{"type": "buttons", "items": Brain._menu(chat)}])
        return _reply({"ok": True, "token": chat.token, "messages": [_shape(first)]})

    def _op_say(self, Brain, chat, data):
        text = data.get("text") if isinstance(data.get("text"), str) else ""
        names = self._keep_files(chat, data.get("files"))
        if names:
            text = ("%s\n[Attached: %s]" % (text, ", ".join(names))).strip()
        if not text.strip():
            return _fail("Please write a message.")
        return self._say(Brain._answer(chat, text))

    def _op_do(self, Brain, chat, data):
        """A button with a fixed answer: no AI involved."""
        allowed = {b["do"]: b["label"] for b in Brain._menu(chat) if b.get("do")}
        allowed.update({b["do"]: b["label"] for m in chat.message_ids for c in json.loads(m.cards or "[]")
                        if c.get("type") == "buttons" for b in c["items"] if b.get("do")})
        do = data.get("do")
        if do not in allowed:
            return _fail("That is not available here.")
        name, _sep, arg = do.partition(":")
        method = getattr(Brain, "_do_" + name, None)
        if not method:
            return _fail("That is not available here.")
        chat._add("person", allowed[do])
        text, cards = method(chat, arg) if arg else method(chat)
        return self._say(chat._add("akbar", text, cards=cards))

    def _op_form(self, Brain, chat, data):
        """Open a form, or send its values back to be checked. Nothing is saved until Confirm."""
        self._keep_files(chat, data.get("files"))
        values = data.get("values") if isinstance(data.get("values"), dict) else {}
        card = Brain._prepare(chat, data.get("form"), values)
        if card["type"] == "form":
            text = "Please add: %s." % ", ".join(card["missing"]) if values else "Fill in what you know."
        else:
            text = "Please check this. Nothing is sent until you press the button."
        return self._say(chat._add("akbar", text, cards=[card]))

    def _op_confirm(self, Brain, chat, data):
        try:
            action = int(data.get("action"))
        except (TypeError, ValueError):
            return _fail("That is not available here.")
        return self._say(Brain._confirm(chat, action, bool(data.get("yes"))))

    def _op_rate(self, Brain, chat, data):
        message = chat.message_ids.filtered(lambda m: m.id == data.get("message") and m.author == "akbar")
        if not message or data.get("rating") not in ("up", "down"):
            return _fail("That is not available here.")
        note = data.get("note") if isinstance(data.get("note"), str) else ""
        message.sudo().write({"rating": data["rating"], "rating_note": note[:500] or message.rating_note})
        if data["rating"] == "down":
            chat._flag("Marked not helpful")
        return _reply({"ok": True})

    def _op_email(self, Brain, chat, data):
        if chat.user_id:
            return _fail("You are already signed in.")
        problem = chat._code_send(data.get("email") if isinstance(data.get("email"), str) else "")
        return _fail(problem) if problem else _reply({"ok": True})

    def _op_code(self, Brain, chat, data):
        if chat.user_id:
            return _fail("You are already signed in.")
        problem = chat._code_check(data.get("code"))
        if problem:
            return _fail(problem)
        text, cards = Brain._hello(chat)
        return self._say(chat._add("akbar", text, cards=cards + [{"type": "buttons", "items": Brain._menu(chat)}]))

    def _say(self, message):
        return _reply({"ok": True, "messages": [_shape(message)]})

    def _keep_files(self, chat, files):
        if not files:
            return []
        if not isinstance(files, list) or len(files) + len(chat._files()) > MAX_FILES:
            raise UserError("Please send at most %d files in one chat." % MAX_FILES)
        ready = []
        for f in files:
            name = str((f or {}).get("name") or "") if isinstance(f, dict) else ""
            name = name.replace("\\", "/").rsplit("/", 1)[-1][-120:]
            if "." not in name or name.rsplit(".", 1)[-1].lower() not in FILE_TYPES:
                raise UserError("That file type isn't accepted here. Send a PDF, picture, CAD file, Excel or ZIP.")
            try:
                raw = base64.b64decode(f.get("data") or "", validate=True)
            except (binascii.Error, TypeError, ValueError):
                raise UserError("That file did not arrive properly. Please try again.") from None
            if not raw or len(raw) > MAX_FILE:
                raise UserError("Files up to 3 MB work here. For larger ones use ordershed.com/upload/.")
            ready.append({"name": name, "raw": raw, "res_model": "akbar.chat", "res_id": chat.id})
        request.env["ir.attachment"].sudo().create(ready)
        return [r["name"] for r in ready]
