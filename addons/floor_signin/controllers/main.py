# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""One sign-in page for every company on this server.

    GET/POST /floor/signin   the product address (floor.ordershed.com): email and password.
                             Runs without a database, so the add-on is loaded server-wide (--load).
    POST     /floor/enter    each company's own address: takes the one-time token and opens the session.

The password is checked against each company's database with Odoo's own login
(same lock-out after repeated failures). Which company an email belongs to is
only revealed after the password is right. The token lives 60 seconds, works
once, and a user with two-factor turned on is still asked for the code.
"""

import logging
import os
import secrets
import time
from collections import defaultdict, deque

from markupsafe import Markup, escape

from odoo import SUPERUSER_ID, api, http
from odoo.exceptions import AccessDenied
from odoo.http import request
from odoo.http.session import authenticate
from odoo.modules.registry import Registry
from odoo.service import db as db_service

from odoo.addons.web.controllers.utils import _get_login_redirect_url, ensure_db

_logger = logging.getLogger(__name__)

PER_10_MIN = 20
_hits = defaultdict(deque)

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Sign in | OrderShed Floor</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#EDF3FA;color:#1C2B3F;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:24px}
main{width:100%%;max-width:400px;background:#fff;border:1px solid #C9D8E8;border-radius:8px;padding:32px}
h1{font-size:22px;margin:0 0 4px}p{margin:0 0 20px;color:#55677D;font-size:15px}
label{display:block;font-size:13px;font-weight:600;margin:16px 0 6px}
input{width:100%%;font:inherit;padding:11px 12px;border:1px solid #9DB3CB;border-radius:5px}input:focus{outline:2px solid #2F6BAD;outline-offset:1px}
button{width:100%%;margin-top:22px;font:inherit;font-weight:600;color:#fff;background:#2F6BAD;border:0;border-radius:5px;padding:12px;cursor:pointer}button:hover{background:#25568C}
button.co{margin-top:10px;background:#fff;color:#1C2B3F;border:1px solid #9DB3CB;text-align:left}button.co:hover{border-color:#2F6BAD;background:#F6F9FC}
.err{background:#FBECE9;color:#8A2D1F;border-radius:5px;padding:10px 12px;font-size:14px;margin-bottom:4px}
.foot{margin:22px 0 0;font-size:13.5px}.foot a{color:#2F6BAD}
.brand{font-weight:700;letter-spacing:.02em;color:#2F6BAD;font-size:14px;margin-bottom:18px}
</style></head><body><main><div class="brand">OrderShed Floor</div>%s</main></body></html>"""

FORM = """<h1>Sign in</h1><p>One login for your company's Floor.</p>%s
<form method="post" action="/floor/signin">
<label for="login">Email</label><input id="login" name="login" type="email" autocomplete="username" required autofocus value="%s">
<label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required>
<button type="submit">Sign in</button></form>
<p class="foot">Forgot your password? Ask your company's Floor administrator to reset it.%s</p>"""


def _page(body, status=200):
    headers = [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY")]
    return request.make_response(PAGE % body, headers=headers, status=status)


def _form(login="", error=""):
    demo = os.environ.get("DEFAULT_HOST")
    err = Markup('<div class="err" role="alert">%s</div>') % error if error else ""
    link = Markup(' <a href="https://%s/web/login">Try the demo</a>') % demo if demo else ""
    return _page(Markup(FORM) % (err, login, link), 200 if not error else 401)


def _company_hosts():
    """database name -> public address, for every company this server serves."""
    root = os.environ.get("ROOT_HOST", "")
    hosts = [h.strip() for h in os.environ.get("FLOOR_HOSTS", "").strip('"').split(",") if h.strip()]
    found = {}
    for host in hosts:
        name = host.split(".", 1)[0]
        if root and host == "%s.%s" % (name, root):
            found[name] = host
    return found


def _too_many():
    ip = request.httprequest.remote_addr or "?"
    now = time.time()
    hits = _hits[ip]
    while hits and now - hits[0] > 600:
        hits.popleft()
    if len(hits) >= PER_10_MIN:
        return True
    hits.append(now)
    return False


class FloorSignin(http.Controller):
    @http.route("/floor/signin", type="http", auth="none", methods=["GET"], csrf=False, save_session=False)
    def signin_page(self, **kw):
        return _form(error="That sign-in link has expired. Please sign in again." if kw.get("expired") else "")

    @http.route("/floor/signin", type="http", auth="none", methods=["POST"], csrf=False, save_session=False)
    def signin(self, login="", password="", **kw):
        login = (login or "").strip()
        if _too_many():
            return _form(login, "Too many attempts. Please wait a few minutes and try again.")
        if not login or not password:
            return _form(login, "Enter your email and password.")
        hosts = _company_hosts()
        existing = set(db_service.list_dbs(True))
        matches = []
        for dbname, host in sorted(hosts.items()):
            if dbname not in existing:
                continue
            try:
                registry = Registry(dbname)
                with registry.cursor() as cr:
                    env = api.Environment(cr, SUPERUSER_ID, {})
                    Users = env["res.users"]
                    if not hasattr(Users, "_floor_signin_mint"):
                        continue  # this add-on is not installed in that company's Floor
                    if not Users.search(Users._get_login_domain(login), limit=1):
                        continue
                    try:
                        info = Users._login({"type": "password", "login": login, "password": password}, {"interactive": True})
                    except AccessDenied:
                        continue
                    user = Users.browse(info["uid"])
                    token = secrets.token_urlsafe(32)
                    user._floor_signin_mint(token)
                    matches.append((host, user.company_id.name or dbname, user.login, token))
            except Exception:
                _logger.exception("Single sign-in: could not check database %s", dbname)
        if not matches:
            return _form(login, "That email or password is not right.")
        forms = Markup("").join(
            Markup('<form method="post" action="https://%s/floor/enter"><input type="hidden" name="login" value="%s">'
                   '<input type="hidden" name="token" value="%s"><button class="co" type="submit">%s</button></form>')
            % (host, user_login, token, company)
            for host, company, user_login, token in matches
        )
        if len(matches) == 1:
            body = Markup('<h1>Signing you in</h1><p>Taking you to %s.</p>%s<script>document.forms[0].submit()</script>') % (matches[0][1], forms)
        else:
            body = Markup("<h1>Choose a company</h1><p>Your login works for more than one.</p>%s") % forms
        return _page(body)

    @http.route("/floor/enter", type="http", auth="none", methods=["POST"], csrf=False, readonly=False)
    def enter(self, login="", token="", **kw):
        ensure_db()
        root = os.environ.get("ROOT_HOST")
        back = "https://%s/floor/signin?expired=1" % root if root else "/web/login"
        try:
            info = authenticate(request.session, request.env, {"type": "floor_token", "login": login, "token": token})
        except AccessDenied:
            return request.redirect(back, 303, local=False)
        return request.redirect(_get_login_redirect_url(info["uid"], "/odoo"), 303)
