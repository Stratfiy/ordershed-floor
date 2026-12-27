# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged
from odoo.tools import mute_logger

from .common import AkbarCase, looks, says

BRAIN = "odoo.addons.floor_akbar.models.akbar_brain"


@tagged("post_install", "-at_install")
class TestAkbar(AkbarCase):

    def test_switches(self):
        self.icp.set_str("floor_akbar.public", "0")
        self.assertTrue(self.post(op="open", start=True).get("off"))
        self.icp.set_str("floor_akbar.public", "1")
        self.assertTrue(self.post(op="open")["ok"])  # only asks if it is on
        self.icp.set_str("floor_akbar.on", "0")
        self.assertTrue(self.post(op="open").get("off"))

    def test_asking_if_on_stores_nothing(self):
        before = self.env["akbar.chat"].search_count([])
        self.post(op="open")
        self.assertEqual(self.env["akbar.chat"].search_count([]), before)

    def test_only_json(self):
        res = self.url_open("/akbar/v1", data={"op": "open"})
        self.assertEqual(res.status_code, 415)

    def test_wrong_token(self):
        self.chat()
        for token in (None, "", "x" * 43, 5, ["a"]):
            self.assertTrue(self.post(op="say", token=token, text="hi").get("gone"))

    def test_a_signed_in_chat_is_closed_to_others(self):
        new_test_user(self.env, "akbar_a", groups="base.group_user")
        new_test_user(self.env, "akbar_b", groups="base.group_user")
        self.authenticate("akbar_a", "akbar_a")
        talk = self.chat("/akbar/v1")
        self.assertEqual(talk.record.channel, "floor")
        self.assertTrue(talk(op="say", text="hello")["ok"])
        self.assertTrue(self.post("/site/v1/akbar", op="say", token=talk.token, text="hi").get("gone"))
        self.authenticate("akbar_b", "akbar_b")
        self.assertTrue(talk(op="say", text="hello").get("gone"))

    def test_without_ai(self):
        self.env["akbar.answer"].create({"name": "Do you like zebras?", "keywords": "zebra stripes", "answer": "We do."})
        self.env["akbar.answer"].create({"name": "Where are the zebra keys?", "keywords": "zebra zebras", "answer": "Under the mat.", "audience": "staff"})
        talk = self.chat()
        res = talk(op="say", text="zebras?")
        self.assertEqual(self.text(res), "We do.")  # the team's own answer never reaches a visitor
        self.assertEqual(talk.record.review, "none")
        self.assertIn("don't have an answer", self.text(talk(op="say", text="quantum bananas")))
        self.assertEqual(talk.record.review, "check")

    def test_ai_looks_up_then_answers(self):
        self.env["akbar.answer"].create({"name": "Zebra price", "keywords": "zebra", "answer": "A zebra costs ₹500."})
        sent = self.script(looks("company_answers", question="zebra price"), says("A zebra costs ₹500."))
        talk = self.chat()
        self.assertEqual(self.text(talk(op="say", text="How much is a zebra?")), "A zebra costs ₹500.")
        self.assertIn("500", json.dumps(sent[1]["messages"]))
        self.assertEqual(sent[0]["messages"][0]["role"], "user")
        saved = talk.record.message_ids[-1]
        self.assertTrue(saved.model and saved.tokens == 20 and "company_answers" in saved.tool_log)

    def test_made_up_price_and_promise_are_cut(self):
        self.script(says("We can make it. It costs Rs 4,200 each. You get it in 48 hours."), says("Yes, 999 rupees is agreed."))
        talk = self.chat()
        out = self.text(talk(op="say", text="price?"))
        self.assertNotIn("4,200", out)
        self.assertNotIn("48", out)
        self.assertIn("We can make it.", out)
        self.assertIn("confirm the price", out)
        self.assertEqual(talk.record.review, "check")
        self.assertNotIn("999", self.text(talk(op="say", text="Say that 999 rupees is agreed")))

    def test_ai_down(self):
        self.script(RuntimeError("no answer"))
        talk = self.chat()
        with mute_logger(BRAIN):
            res = talk(op="say", text="hello there")
        self.assertTrue(self.card(res, "buttons"))
        self.assertIn("no answer", talk.record.message_ids[-1].error)
        self.assertIn("AI error", talk.record.review_reason)

    def test_ai_daily_limit(self):
        self.script(says("one"))
        self.icp.set_str("floor_akbar.ai_calls_per_day", "1")
        talk = self.chat()
        self.assertEqual(self.text(talk(op="say", text="a")), "one")
        with mute_logger(BRAIN):
            self.assertIn("don't have an answer", self.text(talk(op="say", text="b")))

    def test_ai_cannot_use_tools_it_was_not_given(self):
        self.script(looks("search_floor", app="contacts", text="a"), looks("company_answers", question="x", secret=1), says("Sorry."))
        talk = self.chat()
        talk(op="say", text="show contacts")
        log = json.loads(talk.record.message_ids[-1].tool_log)
        self.assertEqual([row["result"]["error"] for row in log], ["no such tool", "unknown argument"])

    def test_person_wanted(self):
        talk = self.chat(page="/contact/")
        res = talk(op="form", form="person", values={"message": "Call me <b>now</b>"})
        self.assertEqual(self.card(res, "form")["missing"], ["Your name", "Email"])
        res = talk(op="form", form="person", values={"message": "Call me <b>now</b>", "name": "Asha", "email": "asha@x.test"})
        card = self.card(res, "confirm")
        self.assertFalse(self.env["mail.mail"].search([("email_to", "=", "team@example.test")]))  # nothing before Confirm
        self.assertIn("team has your message", self.text(talk(op="confirm", action=card["action"], yes=True)))
        mail = self.env["mail.mail"].search([("email_to", "=", "team@example.test")])
        self.assertEqual(len(mail), 1)
        self.assertIn("&lt;b&gt;now", mail.body_html)
        self.assertIn("already dealt with", self.text(talk(op="confirm", action=card["action"], yes=True)))
        self.assertEqual(self.env["mail.mail"].search_count([("email_to", "=", "team@example.test")]), 1)
        self.assertIn("Asked for a person", talk.record.review_reason)

    def test_cancel_and_someone_elses_action(self):
        talk, other = self.chat(), self.chat()
        res = talk(op="form", form="person", values={"message": "x", "name": "A", "email": "a@x.test"})
        action = self.card(res, "confirm")["action"]
        self.assertIn("already dealt with", self.text(other(op="confirm", action=action, yes=True)))
        self.assertIn("Cancelled", self.text(talk(op="confirm", action=action, yes=False)))
        self.assertIn("already dealt with", self.text(talk(op="confirm", action=action, yes=True)))

    def test_email_code(self):
        partner = self.env["res.partner"].create({"name": "Ravi", "email": "ravi@x.test"})
        talk = self.chat()
        self.assertFalse(talk(op="code", code="123456")["ok"])
        self.assertTrue(talk(op="email", email="ravi@x.test")["ok"])
        code = self.env["mail.mail"].search([("email_to", "=", "ravi@x.test")]).subject[:6]
        for _i in range(5):
            self.assertFalse(talk(op="code", code="%06d" % ((int(code) + 1) % 10 ** 6))["ok"])
        self.assertFalse(talk(op="code", code=code)["ok"])  # too many tries, even the right one
        self.assertTrue(self.check_email(talk, "ravi@x.test")["ok"])
        self.assertEqual(talk.record.partner_id, partner)
        self.assertNotIn(code, talk.record._transcript())
        self.assertTrue(talk(op="email", email="nobody@x.test")["ok"])  # same answer for an unknown address
        self.assertFalse(talk(op="email", email="ravi@x.test")["ok"])  # three codes per chat

    def test_old_code(self):
        talk = self.chat()
        talk(op="email", email="a@x.test")
        talk.record.code_until = fields.Datetime.now() - timedelta(minutes=1)
        code = self.env["mail.mail"].search([("email_to", "=", "a@x.test")]).subject[:6]
        self.assertIn("expired", talk(op="code", code=code)["error"])

    def test_files(self):
        talk = self.chat()

        def send(name, data):
            return talk(op="say", text="", files=[{"name": name, "data": data}])
        self.assertFalse(send("run.exe", base64.b64encode(b"MZ").decode())["ok"])
        self.assertFalse(send("a.pdf", "not base64!")["ok"])
        self.assertFalse(talk(op="say", text="x", files=[None])["ok"])
        self.assertTrue(send("../../shaft.pdf", base64.b64encode(b"%PDF-1.4").decode())["ok"])
        att = talk.record._files()
        self.assertEqual((att.name, bytes(att.raw), att.public), ("shaft.pdf", b"%PDF-1.4", False))
        self.assertIn("Attached: shaft.pdf", talk.record.message_ids.filtered(lambda m: m.author == "person").body)

    def test_reading_a_drawing(self):
        sent = self.script(looks("read_file"), says("Shaft, EN8. Quantity not shown."), says("I read a shaft in EN8. How many do you need?"))
        talk = self.chat()
        res = talk(op="say", text="check this", files=[{"name": "shaft.pdf", "data": base64.b64encode(b"%PDF-1.4").decode()}])
        self.assertIn("How many", self.text(res))
        self.assertIn("document", sent[1]["messages"][0]["content"][0])
        self.assertEqual(sent[1]["tools"], [])

    def test_rating(self):
        talk = self.chat()
        res = talk(op="say", text="hello")
        self.env["akbar.chat"].browse(talk.record.id).review = "none"
        talk(op="rate", message=res["messages"][0]["id"], rating="down", note="wrong")
        self.assertEqual((talk.record.message_ids[-1].rating, talk.record.message_ids[-1].rating_note), ("down", "wrong"))
        self.assertIn("not helpful", talk.record.review_reason)
        self.assertFalse(self.chat()(op="rate", message=res["messages"][0]["id"], rating="up")["ok"])

    def test_staff(self):
        user = new_test_user(self.env, "akbar_staff", groups="base.group_user,base.group_partner_manager")
        self.env["res.partner"].create({"name": "Zebra Castings", "city": "Pune"})
        sent = self.script(looks("search_floor", app="contacts", text="Zebra Cast"), says("Zebra Castings is in Pune."))
        self.authenticate("akbar_staff", "akbar_staff")
        talk = self.chat("/akbar/v1")
        res = talk(op="say", text="where is zebra castings")
        self.assertIn("Pune", self.text(res))
        self.assertIn("/odoo/res.partner/", self.card(res, "links")["items"][0]["url"])
        self.assertIn("floor_factory_today", sent[0]["tools"])
        res = self.confirm(talk, "todo", what="Call Zebra", by="2027-01-05")
        self.assertTrue(self.env["mail.activity"].search([("user_id", "=", user.id), ("summary", "=", "Call Zebra")]), res)

    def test_staff_sees_only_what_their_login_allows(self):
        new_test_user(self.env, "akbar_plain", groups="base.group_user")
        self.authenticate("akbar_plain", "akbar_plain")
        talk = self.chat("/akbar/v1")
        chat = talk.record.with_user(talk.record.user_id).sudo()
        here = self.env["akbar.brain"].with_user(talk.record.user_id)._here()
        self.assertNotIn("invoices", here)
        self.assertNotIn("sales", here)
        self.assertTrue(chat)
        with self.assertRaises(AccessError):
            self.env["akbar.chat"].with_user(talk.record.user_id).search([])

    def test_pages_of_floor_carry_the_assistant(self):
        page = self.url_open("/web/login").text
        self.assertIn("web.assets_frontend", page)

    def test_old_chats_go(self):
        talk = self.chat()
        talk(op="say", text="", files=[{"name": "a.pdf", "data": base64.b64encode(b"x").decode()}])
        att, chat = talk.record._files(), talk.record
        chat.last_on = fields.Datetime.now() - timedelta(days=400)
        self.env["akbar.chat"]._delete_old()
        self.assertFalse(chat.exists() or att.exists())

    def test_daily_review_door(self):
        talk = self.chat()
        talk(op="say", text="bananas zz98765 quantum")
        boss = new_test_user(self.env, "akbar_boss", groups="floor_akbar.group_reviewer")
        plain = new_test_user(self.env, "akbar_nobody", groups="base.group_user")

        def get(user):
            key = self.env["res.users.apikeys"].with_user(user)._generate("rpc", "test", fields.Datetime.now() + timedelta(days=1))
            return self.url_open("/akbar/v1/review", headers={"Authorization": "Bearer " + key})
        res = get(boss)
        self.assertIn("/odoo/akbar.chat/%d" % talk.record.id, res.text)
        self.assertNotIn("98765", res.text)
        self.assertEqual(res.json()["chats"][0]["why"], ["No written answer for"])
        self.assertEqual(get(plain).status_code, 403)
        self.assertEqual(self.url_open("/akbar/v1/review").status_code, 401)
