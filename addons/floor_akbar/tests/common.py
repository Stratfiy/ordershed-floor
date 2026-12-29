# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import json
from unittest.mock import patch

from odoo.tests import HttpCase

from odoo.addons.floor_akbar.controllers import main


def says(text):
    return {"text": text, "calls": [], "tokens": 10, "message": {"role": "assistant", "content": [{"text": text}]}}


def looks(name, **args):
    use = {"toolUseId": "t1", "name": name, "input": args}
    return {"text": "", "calls": [use], "tokens": 10, "message": {"role": "assistant", "content": [{"toolUse": use}]}}


class AkbarCase(HttpCase):
    """Talks to Decibyl as a browser does. The AI model is replaced by a script of answers."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.icp = cls.env["ir.config_parameter"].sudo()
        for key, value in (("public", "1"), ("ai", "0"), ("on", "1"), ("team_email", "team@example.test")):
            cls.icp.set_str("floor_akbar." + key, value)
        main._hits.clear()

    def setUp(self):
        super().setUp()
        main._hits.clear()

    def post(self, url="/site/v1/akbar", **data):
        return self.url_open(url, data=json.dumps(data), headers={"Content-Type": "application/json"}, timeout=60).json()

    def chat(self, url="/site/v1/akbar", page="/"):
        res = self.post(url, op="open", start=True, page=page)
        self.assertTrue(res["ok"], res)
        token = res["token"]
        record = self.env["akbar.chat"].search([("token", "=", token)])

        def talk(**data):
            return self.post(url, token=token, **data)
        talk.first, talk.record, talk.token = res["messages"][0], record, token
        return talk

    def script(self, *answers):
        """Switch the AI on and let it give these answers in turn. Keeps what it was sent."""
        self.icp.set_str("floor_akbar.ai", "1")
        todo, sent = list(answers), []

        def _model(brain, system, messages, tools):
            sent.append({"system": system, "messages": json.loads(json.dumps(messages, default=str)), "tools": [t["toolSpec"]["name"] for t in tools or []]})
            answer = todo.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        patcher = patch.object(type(self.env["akbar.brain"]), "_model", _model)
        patcher.start()
        self.addCleanup(patcher.stop)
        return sent

    def card(self, res, kind):
        return next((c for m in res["messages"] for c in m["cards"] if c["type"] == kind), None)

    def text(self, res):
        return " ".join(m["text"] for m in res.get("messages", []))

    def confirm(self, talk, form, **values):
        """Fill a form, check the card, press Confirm."""
        res = talk(op="form", form=form, values=values)
        self.assertTrue(res.get("ok"), res)
        card = self.card(res, "confirm")
        self.assertTrue(card, res)
        return talk(op="confirm", action=card["action"], yes=True)

    def check_email(self, talk, email):
        """Go through the emailed code."""
        self.assertTrue(talk(op="email", email=email)["ok"])
        mail = self.env["mail.mail"].sudo().search([("email_to", "=", email), ("subject", "like", "is your OrderShed code")], order="id desc", limit=1)
        return talk(op="code", code=mail.subject[:6])
