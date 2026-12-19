# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestMcp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin = cls.env.ref("base.user_admin")
        cls.key = (
            cls.env["res.users.apikeys"].with_user(admin).sudo().with_user(admin)
            ._generate("rpc", "mcp test", fields.Datetime.now() + timedelta(days=1))
        )

    def _post(self, payload, key=True):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer %s" % self.key
        return self.url_open("/mcp", data=json.dumps(payload), headers=headers)

    def _rpc(self, method, params=None):
        answer = self._post({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
        self.assertEqual(answer.status_code, 200)
        return answer.json()

    def test_needs_a_key(self):
        answer = self._post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, key=False)
        self.assertEqual(answer.status_code, 401)
        headers = {"Content-Type": "application/json", "Authorization": "Bearer wrong-key"}
        answer = self.url_open("/mcp", data="{}", headers=headers)
        self.assertEqual(answer.status_code, 401)

    def test_initialize_and_notifications(self):
        result = self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}})["result"]
        self.assertEqual(result["protocolVersion"], "2025-03-26")
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["serverInfo"]["name"], "ordershed-floor")
        future = self._rpc("initialize", {"protocolVersion": "2999-01-01"})["result"]
        self.assertEqual(future["protocolVersion"], "2025-06-18")
        note = self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(note.status_code, 202)
        self.assertEqual(self._rpc("ping")["result"], {})

    def test_tools_are_listed_and_read_only(self):
        tools = self._rpc("tools/list")["result"]["tools"]
        names = {t["name"] for t in tools}
        # other add-ons may add read-only tools of their own
        self.assertLessEqual({
            "factory_today", "list_jobs", "list_machines", "money_to_collect",
            "bills_to_pay", "orders_to_deliver", "pending_approvals",
        }, names)
        for tool in tools:
            self.assertTrue(tool["annotations"]["readOnlyHint"])
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def test_every_tool_answers(self):
        for name in ("factory_today", "list_jobs", "list_machines", "money_to_collect",
                     "bills_to_pay", "orders_to_deliver", "pending_approvals"):
            result = self._rpc("tools/call", {"name": name, "arguments": {}})["result"]
            self.assertFalse(result["isError"], name)
            json.loads(result["content"][0]["text"])

    def test_bad_calls_are_refused_politely(self):
        self.assertTrue(self._rpc("tools/call", {"name": "delete_everything"})["result"]["isError"])
        bad = self._rpc("tools/call", {"name": "list_jobs", "arguments": {"limit": 5000}})["result"]
        self.assertTrue(bad["isError"])
        bad = self._rpc("tools/call", {"name": "list_jobs", "arguments": {"status": "x' OR 1=1"}})["result"]
        self.assertTrue(bad["isError"])
        bad = self._rpc("tools/call", {"name": "factory_today", "arguments": {"extra": 1}})["result"]
        self.assertTrue(bad["isError"])
        self.assertEqual(self._rpc("resources/list")["error"]["code"], -32601)
        broken = self.url_open(
            "/mcp", data="{not json", headers={"Authorization": "Bearer %s" % self.key}
        )
        self.assertEqual(broken.status_code, 400)

    def test_a_login_without_rights_sees_none_of_the_shop(self):
        portal = self.env["res.users"].create({
            "name": "Portal Person", "login": "portal.person@example.com",
            "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])],
        })
        Mcp = self.env["floor.mcp"].with_user(portal)
        for name in ("list_jobs", "money_to_collect", "bills_to_pay", "orders_to_deliver"):
            data = json.loads(Mcp._call(name, {})["content"][0]["text"])
            rows = data.get("jobs") or data.get("documents") or data.get("orders") or []
            self.assertTrue(data.get("available") is False or not rows, name)
