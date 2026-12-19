import json
from datetime import timedelta

from odoo import fields
from odoo.tests import HttpCase, tagged


@tagged("post_install", "-at_install")
class TestShopApi(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin = cls.env.ref("base.user_admin")
        cls.key = (cls.env["res.users.apikeys"].with_user(admin).sudo().with_user(admin)
                   ._generate("rpc", "shop api test", fields.Datetime.now() + timedelta(days=1)))
        cls.buyer = cls.env["res.partner"].create({"name": "Deccan Motion Systems", "is_company": True,
                                                   "credit_limit": 200000})
        cls.buyer.action_os_approve_terms()
        cls.contact = cls.env["res.partner"].create({"name": "R. Kulkarni", "parent_id": cls.buyer.id,
                                                     "email": "stores@deccan.example"})

    def _call(self, path, payload=None, key=True):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer %s" % self.key
        if payload is None:
            return self.url_open(path, headers=headers)
        return self.url_open(path, data=json.dumps(payload), headers=headers)

    def test_needs_a_key(self):
        self.assertEqual(self._call("/shop/api/v1/waiting", {"lines": []}, key=False).status_code, 401)

    def test_waiting_price_and_cart(self):
        answer = self._call("/shop/api/v1/waiting", {
            "email": "stores@deccan.example",
            "lines": [{"part": "Motor housing, rev C", "quantity": 120, "reference": "housing-revC.pdf"},
                      {"part": "Drive shaft Ø20 × 180", "quantity": 120}],
        })
        self.assertEqual(answer.status_code, 200, answer.text)
        data = answer.json()
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["lines"]), 2)
        housing = data["lines"][0]
        self.assertEqual(housing["state"], "pending")

        info = self._call("/shop/api/v1/buyer/%d" % self.contact.id).json()
        self.assertTrue(info["pay_in_30_days"]["approved"])
        self.assertEqual(info["pay_in_30_days"]["credit_free"], 200000)
        self.assertEqual(len(info["waiting_for_price"]), 2)

        priced = self._call("/shop/api/v1/waiting/%d/price" % housing["id"],
                            {"price_each": 398, "lead_days": 18, "add_to_cart": True}).json()
        self.assertTrue(priced["ok"], priced)
        self.assertEqual(priced["line"]["state"], "added")
        line = self.env["os.cart.pending"].browse(housing["id"]).line_id
        self.assertEqual(line.price_unit, 398)
        self.assertEqual(line.order_id.name, data["cart"])

    def test_bad_input(self):
        self.assertEqual(self._call("/shop/api/v1/waiting", {"email": "nobody@x.example",
                                                             "lines": [{"part": "x"}]}).status_code, 404)
        self.assertEqual(self._call("/shop/api/v1/waiting", {"email": "stores@deccan.example",
                                                             "lines": [{"part": "x", "quantity": -1}]}).status_code, 400)
        pending = self.env["os.cart.pending"].create({"name": "Bracket", "partner_id": self.contact.id})
        self.assertEqual(self._call("/shop/api/v1/waiting/%d/price" % pending.id, {"price_each": 0}).status_code, 400)

    def test_mcp_shop_tools(self):
        self.env["os.cart.pending"].create({"name": "Bracket", "partner_id": self.contact.id, "product_qty": 60})
        headers = {"Content-Type": "application/json", "Authorization": "Bearer %s" % self.key}

        def rpc(method, params=None):
            body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
            return self.url_open("/mcp", data=json.dumps(body), headers=headers).json()["result"]

        names = {t["name"] for t in rpc("tools/list")["tools"]}
        self.assertIn("shop_waiting_for_price", names)
        self.assertIn("shop_buyers_on_terms", names)
        waiting = json.loads(rpc("tools/call", {"name": "shop_waiting_for_price", "arguments": {}})["content"][0]["text"])
        self.assertIn("Bracket", [line["part"] for line in waiting["lines"]])
        terms = json.loads(rpc("tools/call", {"name": "shop_buyers_on_terms", "arguments": {}})["content"][0]["text"])
        self.assertIn("Deccan Motion Systems", [b["buyer"] for b in terms["buyers"]])
