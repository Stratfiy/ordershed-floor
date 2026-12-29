# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""One AI for all of Floor: Decibyl, the agents and the older "Read requirement with AI" button.

A first choice and a backup, chosen on the Control page. If the first does not answer, the backup does, in the same request.
Amazon Nova and Claude on Bedrock use the server's own AWS role. Claude with the saved Anthropic key goes straight to Anthropic.
The switch, the daily and monthly limits and the "how many at once" limit of Decibyl count for all of them.
"""
import base64
import json
import logging
import time

from odoo import api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)
ROUTES = [("nova", "Amazon Nova Pro, on Bedrock"), ("claude_key", "Claude, with our Anthropic key"), ("claude_bedrock", "Claude Sonnet 4.6, on Bedrock")]
CLAUDE_BEDROCK = "global.anthropic.claude-sonnet-4-6"
NOVA_MOST = 5000  # longest answer Nova gives, in tokens


def to_claude(messages):
    """Bedrock's message format -> Anthropic's."""
    def block(b):
        if "text" in b:
            return {"type": "text", "text": b["text"]}
        if "document" in b:
            return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(b["document"]["source"]["bytes"]).decode()}}
        if "image" in b:
            return {"type": "image", "source": {"type": "base64", "media_type": "image/" + b["image"]["format"], "data": base64.b64encode(b["image"]["source"]["bytes"]).decode()}}
        if "toolUse" in b:
            return {"type": "tool_use", "id": b["toolUse"]["toolUseId"], "name": b["toolUse"]["name"], "input": b["toolUse"]["input"]}
        r = b["toolResult"]
        return {"type": "tool_result", "tool_use_id": r["toolUseId"], "is_error": r.get("status") == "error",
                "content": "\n".join(c["text"] if "text" in c else json.dumps(c.get("json"), ensure_ascii=False, default=str) for c in r["content"])}
    return [{"role": m["role"], "content": [block(b) for b in m["content"]]} for m in messages]


def from_claude(content):
    """Anthropic's answer -> Bedrock's format, which the rest of Floor uses."""
    out = [{"text": b["text"]} for b in content if b.get("type") == "text" and b.get("text")]
    return out + [{"toolUse": {"toolUseId": b["id"], "name": b["name"], "input": b["input"]}} for b in content if b.get("type") == "tool_use"]


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    @api.model
    def _setting(self, key):
        if key == "floor_akbar.model" and self.env.context.get("ai_model"):
            return self.env.context["ai_model"]
        return super()._setting(key)

    @api.model
    def _routes(self):
        """The first choice, then the backup."""
        get, known = self.env["ir.config_parameter"].sudo().get_str, dict(ROUTES)
        first, second = (get("floor_akbar.ai_first") or "nova").strip(), (get("floor_akbar.ai_second") or "claude_key").strip()
        routes = [r for r in dict.fromkeys((first, second)) if r in known]
        return [r for r in routes if r != "claude_key" or get("ordershed.ai_api_key")] or ["nova"]

    @api.model
    def _model(self, system, messages, tools):
        problem = None
        for route in self._routes():
            try:
                return self._ask(route, system, messages, tools)
            except Exception as exc:
                problem = exc
                _logger.warning("AI %s did not answer: %s", route, str(exc)[:300])
        raise problem

    @api.model
    def _ask(self, route, system, messages, tools):
        most = self.env.context.get("akbar_max_tokens", 700)
        if route == "claude_key":
            return self._ask_with_key(system, messages, tools, most)
        if route == "claude_bedrock":
            brain = self.with_context(ai_model=CLAUDE_BEDROCK)
        else:
            brain = self.with_context(akbar_max_tokens=min(most, NOVA_MOST))
        return dict(super(AkbarBrain, brain)._model(system, messages, tools), model=brain._setting("floor_akbar.model"))

    @api.model
    def _ask_with_key(self, system, messages, tools, most):
        door = self.env["os.ai"]
        key, model = door._settings()
        payload = {"model": model, "max_tokens": most, "system": system, "messages": to_claude(messages)}
        if tools:
            payload["tools"] = [{"name": t["toolSpec"]["name"], "description": t["toolSpec"]["description"], "input_schema": t["toolSpec"]["inputSchema"]["json"]} for t in tools]
        out = door._post(payload, key)
        content, use = from_claude(out.get("content") or []), out.get("usage") or {}
        if not content:
            raise UserError("Claude gave an empty answer.")
        return {"message": {"role": "assistant", "content": content}, "tokens": use.get("input_tokens", 0) + use.get("output_tokens", 0), "model": model,
                "text": "".join(b.get("text", "") for b in content), "calls": [b["toolUse"] for b in content if "toolUse" in b]}

    @api.model
    def _test_routes(self):
        """[(name, worked, words)] from one tiny question to each AI."""
        out = []
        for route, name in ROUTES:
            if route == "claude_key" and not self.env["ir.config_parameter"].sudo().get_str("ordershed.ai_api_key"):
                out.append((name, False, "no key saved"))
                continue
            start = time.time()
            try:
                ans = self.with_context(akbar_max_tokens=200)._ask(route, "Answer with the number only.", [{"role": "user", "content": [{"text": "How many pieces: 40 nos flange, SS 304"}]}], None)
                self.env["os.agent.use"].sudo().create({"tokens": ans["tokens"]})
                right = "40" in ans["text"]
                out.append((name, right, "works, %.1f seconds" % (time.time() - start) if right else "answered, but wrongly"))
            except Exception as exc:
                words = str(exc)
                out.append((name, False, "the server has no AWS permission yet" if "not authorized" in words or "Unable to locate credentials" in words
                            else "waits for Anthropic's use case form in AWS" if "use case" in words else words.split("operation: ")[-1][:140]))
        return out


class OsAi(models.AbstractModel):
    _inherit = "os.ai"

    @api.model
    def ask_json(self, instructions, text="", files=None, max_tokens=4000):
        brain = self.env["akbar.brain"]
        if not brain._on("floor_akbar.ai"):  # the shared AI is off: this button works as before, with its own key
            return super().ask_json(instructions, text=text, files=files, max_tokens=max_tokens)
        if not brain._slot():
            raise UserError("The AI is busy, or today's or this month's limit is reached. Try again in a minute, or fill the lines by hand.")
        content = []
        for name, data in files or []:
            ext = (name or "").rsplit(".", 1)[-1].lower()
            if ext == "pdf":
                content.append({"document": {"format": "pdf", "name": "attached file", "source": {"bytes": data}}})
            elif ext in ("png", "jpg", "jpeg", "webp"):
                content.append({"image": {"format": "jpeg" if ext == "jpg" else ext, "source": {"bytes": data}}})
        content.append({"text": (text or "") + "\n\nAnswer with one JSON object only, no other text."})
        try:
            out = brain.with_context(akbar_max_tokens=max_tokens)._model(instructions, [{"role": "user", "content": content}], None)
        except Exception as exc:
            raise UserError("The AI did not answer. Try again, or fill the lines by hand.") from exc
        self.env["os.agent.use"].sudo().create({"tokens": out["tokens"]})
        raw = out["text"]
        try:
            return json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        except ValueError as exc:
            raise UserError("The AI answer could not be read. Try again, or fill the lines by hand.") from exc
