# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Alerts into the buyer's own chat channel, through the incoming webhook they make there."""
import logging
from urllib.parse import urlsplit

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
APPS = {  # only these hosts are ever called
    "slack": ("Slack", lambda h: h == "hooks.slack.com"),
    "gchat": ("Google Chat", lambda h: h == "chat.googleapis.com"),
    "teams": ("Microsoft Teams", lambda h: h.endswith((".logic.azure.com", ".api.powerplatform.com"))),
}


class ChatHook(models.Model):
    _name = "os.chat.hook"
    _description = "Chat channel alerts"

    company_id = fields.Many2one("res.partner", "Buyer", required=True, index=True, ondelete="cascade")
    app = fields.Selection([(k, v[0]) for k, v in APPS.items()], required=True)
    url = fields.Char(required=True, groups="base.group_system")
    error = fields.Char(readonly=True)

    @api.model
    def _app_of(self, url):
        try:
            parts = urlsplit((url or "").strip())
            host, port = (parts.hostname or "").lower(), parts.port
        except ValueError:
            host = ""
        if host and parts.scheme == "https" and port in (None, 443) and not parts.username:
            for app, (_name, ours) in APPS.items():
                if ours(host):
                    return app
        raise UserError("That isn't an incoming webhook link from Slack, Microsoft Teams or Google Chat.")

    def _say(self, text, link):
        for hook in self:
            if hook.app == "teams":
                body = {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4",
                    "body": [{"type": "TextBlock", "text": text, "wrap": True}],
                    "actions": [{"type": "Action.OpenUrl", "title": "Open in OrderShed", "url": link}]}}]}
            else:
                safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                body = {"text": "%s\nApprove: %s" % (safe, link)}
            try:
                answer = self._post(hook.url, body)
                hook.error = False if answer < 300 else "The channel answered %s. Make a new webhook link." % answer
            except requests.RequestException:
                _logger.warning("Chat alert %s did not go out", hook.id)
                hook.error = "The channel could not be reached."

    @api.model
    def _post(self, url, body):
        """Separate so tests can replace it."""
        self._app_of(url)
        return requests.post(url, json=body, timeout=8, allow_redirects=False).status_code
