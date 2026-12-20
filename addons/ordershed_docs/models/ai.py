"""One small door to the AI model.

The key lives in a system setting (ordershed.ai_api_key), never in code. Everything the AI returns is a
suggestion: callers show it to a person, who checks it before it touches a quote, product or document.
"""
import base64
import json
import logging

import requests

from odoo import api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"


class OsAi(models.AbstractModel):
    _name = "os.ai"
    _description = "OrderShed AI helper"

    @api.model
    def _settings(self):
        icp = self.env["ir.config_parameter"].sudo()
        key = (icp.get_str("ordershed.ai_api_key") or "").strip()
        if not key:
            raise UserError("AI is not set up yet. Add the API key in Settings > Technical > System Parameters "
                            "as ordershed.ai_api_key.")
        return key, (icp.get_str("ordershed.ai_model") or "").strip() or DEFAULT_MODEL

    @api.model
    def _post(self, payload, key):
        """Separate so tests can replace it."""
        resp = requests.post(API_URL, json=payload, timeout=90, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        if resp.status_code != 200:
            _logger.warning("AI call failed %s: %s", resp.status_code, resp.text[:500])
            raise UserError("The AI service did not answer (%s). Try again, or fill the lines by hand." % resp.status_code)
        return resp.json()

    @api.model
    def ask_json(self, instructions, text="", files=None, max_tokens=4000):
        """Ask for a JSON answer. files: list of (filename, raw bytes) for PDFs and images."""
        key, model = self._settings()
        content = []
        for name, data in files or []:
            low = (name or "").lower()
            b64 = base64.b64encode(data).decode()
            if low.endswith(".pdf"):
                content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}})
            elif low.endswith((".png", ".jpg", ".jpeg", ".webp")):
                mt = "image/png" if low.endswith(".png") else "image/webp" if low.endswith(".webp") else "image/jpeg"
                content.append({"type": "image", "source": {"type": "base64", "media_type": mt, "data": b64}})
        content.append({"type": "text", "text": (text or "") + "\n\nAnswer with one JSON object only, no other text."})
        out = self._post({"model": model, "max_tokens": max_tokens, "system": instructions,
                          "messages": [{"role": "user", "content": content}]}, key)
        raw = "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text").strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            raw = raw[raw.find("{"):]
        try:
            return json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        except ValueError as exc:
            raise UserError("The AI answer could not be read. Try again, or fill the lines by hand.") from exc
