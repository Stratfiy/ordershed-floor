# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from werkzeug.exceptions import Forbidden

from odoo import fields, http
from odoo.http import request

from ..models import linkedin

_logger = logging.getLogger(__name__)
P = "floor_social.linkedin_"


class FloorSocialLinkedin(http.Controller):
    def _publisher(self):
        if not request.env.user.has_group("floor_social.group_manager"):
            raise Forbidden()

    def _redirect_uri(self):
        return request.env["ir.config_parameter"].sudo().get_str("web.base.url") + "/floor_social/linkedin/callback"

    def _back(self, message=None):
        action = request.env.ref("floor_social.action_accounts")
        if message:
            request.session["floor_social_notice"] = message
        return request.redirect(f"/odoo/action-{action.id}")

    @http.route("/floor_social/linkedin/connect", type="http", auth="user")
    def connect(self, **kwargs):
        self._publisher()
        icp = request.env["ir.config_parameter"].sudo()
        state = secrets.token_urlsafe(24)
        request.session["floor_social_state"] = state
        scope = linkedin.PROFILE_SCOPE
        if icp.get_str(P + "pages") == "1":
            scope += " " + (icp.get_str(P + "page_scope") or linkedin.PAGE_SCOPE)
        query = urlencode(
            {
                "response_type": "code",
                "client_id": icp.get_str(P + "client_id"),
                "redirect_uri": self._redirect_uri(),
                "state": state,
                "scope": scope,
            }
        )
        return request.redirect(f"{linkedin.AUTHORIZE_URL}?{query}", local=False)

    @http.route("/floor_social/linkedin/callback", type="http", auth="user")
    def callback(self, code=None, state=None, error=None, error_description=None, **kwargs):
        self._publisher()
        expected = request.session.pop("floor_social_state", None)
        if error:
            return self._problem(f"LinkedIn did not connect: {error_description or error}")
        if not code or not expected or not secrets.compare_digest(state or "", expected):
            return self._problem("That sign-in could not be verified. Start again from Connect LinkedIn.")
        icp = request.env["ir.config_parameter"].sudo()
        version = icp.get_str("floor_social.linkedin_version") or None
        try:
            token = linkedin.exchange_code(
                icp.get_str(P + "client_id"), icp.get_str(P + "client_secret"), code, self._redirect_uri()
            )
            access = token["access_token"]
            expires = fields.Datetime.now() + timedelta(seconds=int(token.get("expires_in") or 0))
            me = linkedin.member(access)
            found = [(f"urn:li:person:{me['sub']}", me.get("name") or "LinkedIn profile", "profile")]
            if icp.get_str(P + "pages") == "1":
                try:
                    found += [(urn, name, "page") for urn, name in linkedin.pages(access, version)]
                except linkedin.LinkedInError as page_error:
                    _logger.warning("LinkedIn pages not listed: %s", page_error)
        except (linkedin.LinkedInError, KeyError) as problem:
            return self._problem(str(problem) or "LinkedIn sent an answer Floor could not read.")
        Account = request.env["floor.social.account"].sudo().with_context(active_test=False)
        company = request.env.company
        for urn, name, kind in found:
            values = {
                "name": name,
                "kind": kind,
                "access_token": access,
                "token_expires": expires,
                "connected_by": request.env.uid,
                "active": True,
            }
            account = Account.search([("urn", "=", urn), ("company_id", "=", company.id)], limit=1)
            if account:
                account.write(values)
            else:
                Account.create(dict(values, urn=urn, platform="linkedin", company_id=company.id))
        return self._back()

    def _problem(self, message):
        return request.render("floor_social.connect_problem", {"message": message})
