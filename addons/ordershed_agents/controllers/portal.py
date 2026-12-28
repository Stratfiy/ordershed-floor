# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import hmac
import json
import logging
import secrets

import requests

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from odoo.addons.ordershed_shop.controllers.buyers import _buyer, _clip

from ..models.agent_task import show
from ..models.buyer_item import number
from ..models.mailbox import MailError

_logger = logging.getLogger(__name__)
MAX_LIST = 5 * 1024 * 1024
PRIVATE = [("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex")]


def _amount(text):
    qty, _unit = number(text)
    if qty is None:
        raise UserError("Please enter a number.")
    return qty


class Agents(http.Controller):

    def _page(self, name, values, private=False):
        response = request.render("ordershed_agents." + name, dict(values, show=show))
        if private:
            response.headers.update(PRIVATE)
        return response

    def _item(self, company, item_id):
        return request.env["os.buyer.item"].sudo().search([("id", "=", item_id), ("company_id", "=", company.id)])

    # ------------------------------------------------------------ stock
    @http.route("/my/stock", type="http", auth="user", website=True)
    def stock(self, **kw):
        return self._stock()

    def _stock(self, said=None, error=None):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        env = request.env
        items = env["os.buyer.item"].sudo().search([("company_id", "=", company.id)])
        coming = env["os.agent.line"].sudo().search([("item_id", "in", items.ids), ("received", "=", False), ("task_id.state", "=", "done"),
                                                     ("task_id.order_id.state", "!=", "cancel")])
        return self._page("stock_page", {"items": items, "coming": coming, "said": said, "error": error, "page_name": "stock",
                                         "edit": lambda i: json.dumps({"id": i.id, "name": i.name, "qty": show(i.qty), "min_qty": show(i.min_qty), "order_qty": show(i.order_qty), "auto": i.auto})})

    @http.route("/my/stock/upload", type="http", auth="user", methods=["POST"], website=True)
    def upload(self, **post):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        f = request.httprequest.files.get("file")
        data = f.read(MAX_LIST + 1) if f else b""
        try:
            if not data:
                raise UserError("Choose a file first.")
            if len(data) > MAX_LIST:
                raise UserError("That file is too big. Please keep it under 5 MB.")
            with request.env.cr.savepoint():
                added, updated, problems = request.env["os.buyer.item"]._upload(request.env.user, company, f.filename, data)
        except UserError as exc:
            return self._stock(error=str(exc))
        said = "%d item%s added, %d updated." % (added, "" if added == 1 else "s", updated)
        return self._stock(said=said, error=("Please check: " + "; ".join(problems[:8]) + ("; and more" if len(problems) > 8 else "")) if problems else None)

    @http.route("/my/stock/add", type="http", auth="user", methods=["POST"], website=True)
    def add(self, **post):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        try:
            name = _clip(post.get("name"), 200)
            if not name:
                raise UserError("Please give the item a name.")
            qty, low, order = (_amount(post.get(k) or "0") for k in ("qty", "min_qty", "order_qty"))
            if min(qty, low, order) < 0:
                raise UserError("Quantities can't be below zero.")
            Item = request.env["os.buyer.item"].sudo()
            item = Item.create({"company_id": company.id, "user_id": request.env.user.id, "name": name, "code": _clip(post.get("code"), 64) or False,
                                "unit": _clip(post.get("unit"), 16) or "nos", "place": _clip(post.get("place"), 64) or False,
                                "min_qty": low, "order_qty": order})
            item._change("counted", qty, request.env.user.name)
        except UserError as exc:
            return self._stock(error=str(exc))
        return request.redirect("/my/stock")

    @http.route("/my/stock/<int:item_id>", type="http", auth="user", methods=["POST"], website=True)
    def change(self, item_id, **post):
        company = _buyer()
        item = self._item(company, item_id) if company else None
        if not item:
            return request.redirect("/my/stock")
        try:
            if post.get("what") == "remove":
                item.active = False
            else:
                low, order = _amount(post.get("min_qty") or "0"), _amount(post.get("order_qty") or "0")
                if min(low, order) < 0:
                    raise UserError("Quantities can't be below zero.")
                item.write({"min_qty": low, "order_qty": order, "auto": bool(post.get("auto"))})
                qty = _amount(post.get("qty") or "0")
                if qty != item.qty:
                    item._change("counted", qty, request.env.user.name)
                else:
                    item._watch(company)
        except UserError as exc:
            return self._stock(error=str(exc))
        return request.redirect("/my/stock")

    @http.route("/my/stock/arrived/<int:line_id>", type="http", auth="user", methods=["POST"], website=True)
    def arrived(self, line_id, **post):
        company = _buyer()
        if company:
            request.env["os.agent.line"].sudo().search(
                [("id", "=", line_id), ("item_id.company_id", "=", company.id)])._arrived(request.env.user.name)
        return request.redirect("/my/stock")

    @http.route("/my/stock/labels", type="http", auth="user", website=True)
    def labels(self, **kw):
        company = _buyer()
        if not company:
            return request.redirect("/my")
        return self._page("labels_page", {"items": request.env["os.buyer.item"].sudo().search([("company_id", "=", company.id)], limit=200)}, private=True)

    # ------------------------------------------------------------ the label on the shelf: no login, stock of one item only
    @http.route("/s/<string:token>", type="http", auth="public", methods=["GET", "POST"], website=True, sitemap=False)
    def scan(self, token, **post):
        item = request.env["os.buyer.item"].sudo().search([("token", "=", token)]) if len(token) > 20 else None
        if not item:
            raise request.not_found()
        said = error = None
        if request.httprequest.method == "POST":
            try:
                kind = post.get("what")
                if kind not in ("used", "received"):
                    raise UserError("Choose Used or Received.")
                qty = _amount(post.get("qty"))
                item._change(kind, qty, _clip(post.get("who"), 60) or "Shelf label")
                said = "%s %s %s." % (show(qty), item.unit or "", kind)
            except UserError as exc:
                error = str(exc)
        return self._page("scan_page", {"item": item, "said": said, "error": error, "who": _clip(post.get("who"), 60)}, private=True)

    # ------------------------------------------------------------ approvals
    @http.route("/a/<string:token>", type="http", auth="public", methods=["GET", "POST"], website=True, sitemap=False)
    def approve_link(self, token, **post):
        """From the person's own email. Opening it changes nothing; only pressing a button does."""
        task = request.env["os.agent.task"].sudo().search([("token", "=", token)]) if len(token) > 30 else None
        if not task:
            raise request.not_found()
        return self._answer(task, "%s, from the email link" % task.user_id.name, post)

    def _answer(self, task, who, post, page="task_page"):
        error = None
        if request.httprequest.method == "POST":
            try:
                with request.env.cr.savepoint():
                    task._decide(post.get("answer") == "yes", who,
                                 {l.id: _amount(post["qty_%d" % l.id] or "0") for l in task.line_ids if "qty_%d" % l.id in post})
            except UserError as exc:
                error = str(exc)
        return self._page(page, {"task": task, "files": task._files(), "open": task._is_open(), "error": error}, private=True)

    @http.route("/my/agents", type="http", auth="user", website=True)
    def agents(self, **kw):
        said = error = None
        company = _buyer()
        if not company:
            return request.redirect("/my")
        env = request.env
        tasks = env["os.agent.task"].sudo().search([("company_id", "=", company.id)], limit=60)
        return self._page("agents_page", {
            "waiting": tasks.filtered(lambda t: t._is_open()), "past": tasks.filtered(lambda t: not t._is_open()), "said": said, "error": error, "page_name": "agents"})

    @http.route("/my/apps", type="http", auth="user", website=True)
    def apps(self, **kw):
        return self._apps()

    def _apps(self, said=None, error=None):
        company, env = _buyer(), request.env
        if not company:
            return request.redirect("/my")
        return self._page("apps_page", {
            "box": env["os.mailbox"].sudo().search([("user_id", "=", env.uid)]), "outlook": bool(env["os.mailbox"]._app()), "ai": env["akbar.brain"]._on("floor_akbar.ai"),
            "hooks": env["os.chat.hook"].sudo().search([("company_id", "=", company.id)]), "said": said, "error": error, "page_name": "apps"})

    @http.route("/my/agents/<int:task_id>", type="http", auth="user", methods=["GET", "POST"], website=True)
    def approve_portal(self, task_id, **post):
        company = _buyer()
        task = request.env["os.agent.task"].sudo().search([("id", "=", task_id), ("company_id", "=", company.id)]) if company else None
        if not task:
            return request.redirect("/my/agents")
        return self._answer(task, request.env.user.name, post, "task_portal")

    # ------------------------------------------------------------ connected apps
    @http.route("/my/agents/outlook", type="http", auth="user", methods=["POST"], website=True)
    def outlook(self, **post):
        Box = request.env["os.mailbox"]
        if post.get("what") == "off":
            Box.sudo().search([("user_id", "=", request.env.uid)]).unlink()
            return request.redirect("/my/apps")
        if not _buyer() or not Box._app():
            return request.redirect("/my/apps")
        request.session["os_outlook_state"] = state = secrets.token_urlsafe(24)
        return request.redirect(Box._login_url(state), local=False)

    @http.route("/my/agents/outlook/back", type="http", auth="user", website=True)
    def outlook_back(self, code=None, state=None, **kw):
        company, expected = _buyer(), request.session.pop("os_outlook_state", None)
        if not company or not code or not expected or not hmac.compare_digest(expected, state or ""):
            return self._apps(error="Outlook was not connected. Please try again.")
        try:
            with request.env.cr.savepoint():
                request.env["os.mailbox"]._connect(request.env.user, company, code)
        except (MailError, requests.RequestException, KeyError) as exc:
            _logger.warning("Outlook sign-in failed: %s", exc if isinstance(exc, MailError) else type(exc).__name__)
            return self._apps(error="Outlook was not connected. If your company blocks new apps, ask your IT person to allow OrderShed.")
        return request.redirect("/my/apps")

    @http.route("/my/agents/chat", type="http", auth="user", methods=["POST"], website=True)
    def chat(self, **post):
        company, Hook = _buyer(), request.env["os.chat.hook"].sudo()
        if not company:
            return request.redirect("/my")
        if (post.get("remove") or "").isdigit():
            Hook.search([("id", "=", int(post["remove"])), ("company_id", "=", company.id)]).unlink()
            return request.redirect("/my/apps")
        try:
            url = (post.get("url") or "").strip()[:2000]
            app = Hook._app_of(url)
            if Hook.search_count([("company_id", "=", company.id)]) >= 5:
                raise UserError("You already have 5 channels. Remove one first.")
            hook = Hook.create({"company_id": company.id, "app": app, "url": url})
            hook._say("OrderShed is connected. Approvals will show up here.", "%s/my/agents" % hook.get_base_url())
        except UserError as exc:
            return self._apps(error=str(exc))
        return self._apps(error=hook.error) if hook.error else self._apps(said="Connected. A test message is in your channel.")
