# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.one_ai import CLAUDE_BEDROCK

NOVA = "apac.amazon.nova-pro-v1:0"


class FakeBedrock:
    """Answers, or fails, per model."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def converse(self, **kw):
        self.calls.append(kw)
        ans = self.answers[kw["modelId"]]
        if isinstance(ans, list):
            ans = ans.pop(0)
        if isinstance(ans, Exception):
            raise ans
        return {"output": {"message": {"role": "assistant", "content": ans if isinstance(ans, tuple) else [{"text": ans}]}}, "usage": {"totalTokens": 30}}


@tagged("post_install", "-at_install")
class TestOneAi(TransactionCase):

    def setUp(self):
        super().setUp()
        self.brain = self.env["akbar.brain"]
        self.set(**{"floor_akbar.ai": "1", "floor_akbar.model": NOVA, "floor_akbar.ai_first": "nova", "floor_akbar.ai_second": "claude_key", "ordershed.ai_api_key": "test-key", "ordershed.ai_model": "claude-test"})
        self.sent = []

    def set(self, **values):
        for key, value in values.items():
            self.env["ir.config_parameter"].set_str(key, value)

    def aws(self, **answers):
        fake = FakeBedrock({NOVA: answers.get("nova", ValueError("nova down")), CLAUDE_BEDROCK: answers.get("claude", ValueError("claude down"))})
        self.startPatcher(patch.object(type(self.brain), "_client", lambda s: fake))
        return fake

    def anthropic(self, *answers):
        left = list(answers)

        def post(_door, payload, key):
            self.sent.append(payload)
            ans = left.pop(0)
            if isinstance(ans, Exception):
                raise ans
            return {"content": ans if isinstance(ans, list) else [{"type": "text", "text": ans}], "usage": {"input_tokens": 10, "output_tokens": 5}}
        self.startPatcher(patch.object(type(self.env["os.ai"]), "_post", post))

    def ask(self, content=None, tools=None):
        return self.brain._model("Rules", [{"role": "user", "content": content or [{"text": "hi"}]}], tools)

    def test_first_choice_answers_alone(self):
        self.aws(nova="from nova")
        self.anthropic()
        out = self.ask()
        self.assertEqual((out["text"], out["model"], self.sent), ("from nova", NOVA, []))

    def test_backup_takes_over(self):
        self.aws()
        self.anthropic("from claude")
        out = self.ask()
        self.assertEqual((out["text"], out["model"], out["tokens"]), ("from claude", "claude-test", 15))

    def test_order_can_be_turned_round(self):
        self.set(**{"floor_akbar.ai_first": "claude_bedrock", "floor_akbar.ai_second": "nova"})
        fake = self.aws(claude="from claude", nova="from nova")
        self.assertEqual(self.ask()["model"], CLAUDE_BEDROCK)
        fake.answers[CLAUDE_BEDROCK] = ValueError("form missing")
        self.assertEqual(self.ask()["model"], NOVA)

    def test_no_backup_no_key_and_junk_settings(self):
        self.set(**{"floor_akbar.ai_second": "none"})
        self.assertEqual(self.brain._routes(), ["nova"])
        self.set(**{"floor_akbar.ai_second": "claude_key", "ordershed.ai_api_key": ""})
        self.assertEqual(self.brain._routes(), ["nova"])
        self.set(**{"floor_akbar.ai_first": "junk", "floor_akbar.ai_second": "junk"})
        self.assertEqual(self.brain._routes(), ["nova"])
        self.aws()
        with self.assertRaises(ValueError):
            self.ask()

    def test_files_and_look_ups_survive_the_change_of_format(self):
        """A look-up started by Nova is finished by Claude."""
        self.aws()
        self.anthropic([{"type": "thinking", "thinking": "hm"}, {"type": "text", "text": "Looking"}, {"type": "tool_use", "id": "t2", "name": "find_order", "input": {"number": "S2"}}])
        tools = [self.brain._spec("find_order", "Find an order", {"number": {"type": "string"}}, ["number"])]
        out = self.brain._model("Rules", [
            {"role": "user", "content": [{"document": {"format": "pdf", "name": "x", "source": {"bytes": b"%PDF"}}}, {"image": {"format": "jpeg", "source": {"bytes": b"JPG"}}}, {"text": "Where is S1?"}]},
            {"role": "assistant", "content": [{"toolUse": {"toolUseId": "t1", "name": "find_order", "input": {"number": "S1"}}}]},
            {"role": "user", "content": [{"toolResult": {"toolUseId": "t1", "content": [{"json": {"result": {"state": "sent"}}}]}}]}], tools)
        sent = self.sent[0]
        pdf, photo, words = sent["messages"][0]["content"]
        self.assertEqual((pdf["type"], pdf["source"]["media_type"], base64.b64decode(pdf["source"]["data"])), ("document", "application/pdf", b"%PDF"))
        self.assertEqual((photo["source"]["media_type"], words["text"]), ("image/jpeg", "Where is S1?"))
        self.assertEqual(sent["messages"][1]["content"], [{"type": "tool_use", "id": "t1", "name": "find_order", "input": {"number": "S1"}}])
        self.assertEqual((sent["messages"][2]["content"][0]["tool_use_id"], sent["messages"][2]["content"][0]["content"]), ("t1", '{"result": {"state": "sent"}}'))
        self.assertEqual(sent["tools"][0]["input_schema"]["required"], ["number"])
        self.assertEqual(out["calls"], [{"toolUseId": "t2", "name": "find_order", "input": {"number": "S2"}}])
        self.assertEqual([list(b) for b in out["message"]["content"]], [["text"], ["toolUse"]])

    def test_a_chat_is_answered_by_the_backup_and_says_so(self):
        self.set(**{"floor_akbar.on": "1"})
        self.aws()
        self.anthropic("Hello, how can I help?")
        chat = self.env["akbar.chat"].create({"user_id": self.env.user.id, "channel": "floor", "token": "one-ai-test"})
        message = self.brain._answer(chat, "hello")
        self.assertEqual((message.body, message.model, message.error), ("Hello, how can I help?", "claude-test", False))

    def test_both_down_a_chat_still_answers(self):
        self.aws()
        self.anthropic(UserError("503"))
        chat = self.env["akbar.chat"].create({"user_id": self.env.user.id, "channel": "floor", "token": "one-ai-test"})
        message = self.brain._answer(chat, "hello")
        self.assertTrue(message.body)
        self.assertTrue(message.error)

    def test_the_old_button_uses_the_same_ai(self):
        fake = self.aws(nova='Here: {"lines": [1]} ok')
        self.anthropic()
        before = self.brain._used("2000-01-01", "2000-01-01")
        out = self.env["os.ai"].ask_json("Read", "10 bolts", files=[("a.PDF", b"%PDF"), ("b.jpg", b"J")], max_tokens=8000)
        self.assertEqual((out, self.sent), ({"lines": [1]}, []))
        self.assertEqual([list(b)[0] for b in fake.calls[0]["messages"][0]["content"]], ["document", "image", "text"])
        self.assertEqual(fake.calls[0]["inferenceConfig"]["maxTokens"], 5000, "Nova's longest answer")
        after = self.brain._used("2000-01-01", "2000-01-01")
        self.assertEqual((after[0] - before[0], after[1] - before[1]), (1, 30), "counts in the limits")
        self.set(**{"floor_akbar.ai_tokens_per_month": "0"})
        with self.assertRaises(UserError):
            self.env["os.ai"].ask_json("Read", "10 bolts")

    def test_the_old_button_with_the_shared_ai_off(self):
        self.set(**{"floor_akbar.ai": "0"})
        fake = self.aws(nova="x")
        self.anthropic('{"lines": []}')
        self.assertEqual(self.env["os.ai"].ask_json("Read", "10 bolts"), {"lines": []})
        self.assertFalse(fake.calls, "as before: its own key only")

    def test_junk_and_silence_are_said_plainly(self):
        self.aws(nova="no json")
        self.anthropic(UserError("503"))
        with self.assertRaisesRegex(UserError, "could not be read"):
            self.env["os.ai"].ask_json("Read", "x")
        self.aws()
        with self.assertRaisesRegex(UserError, "did not answer"):
            self.env["os.ai"].ask_json("Read", "x")

    def test_the_test_button(self):
        self.aws(nova="40", claude=ValueError("operation: Model use case details have not been submitted"))
        self.anthropic("41")
        self.assertEqual([(worked, words.split(",")[0]) for _n, worked, words in self.brain._test_routes()], [(True, "works"), (False, "answered"), (False, "waits for Anthropic's use case form in AWS")])
