from odoo import Command
from odoo.tests import HttpCase, tagged, new_test_user


@tagged("post_install", "-at_install")
class TestSellerCatalogue(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.os_markup_percent = 15.0
        cls.seller_user = new_test_user(cls.env, "shopseller", groups="base.group_portal", name="Shop B sales")
        cls.shop = cls.env["res.partner"].create({"name": "Shop B, Peenya", "is_company": True, "os_is_seller": True})
        cls.seller_user.partner_id.parent_id = cls.shop
        cls.other_user = new_test_user(cls.env, "othershop", groups="base.group_portal", name="Shop C")
        cls.other = cls.env["res.partner"].create({"name": "Shop C", "is_company": True, "os_is_seller": True})
        cls.other_user.partner_id.parent_id = cls.other
        cls.buyer_user = new_test_user(cls.env, "plainbuyer", groups="base.group_portal", name="A buyer")

    def test_seller_lists_updates_and_sells(self):
        self.authenticate("shopseller", "shopseller")
        home = self.url_open("/my")
        self.assertIn("os_catalogue_link", home.text)
        page = self.url_open("/my/catalogue")
        self.assertIn("Your catalogue", page.text)

        # one product by form
        res = self.url_open("/my/catalogue/save", data={
            "csrf_token": self.csrf_token(), "name": "Spacer sleeve EN8 Ø20", "part_number": "SB-SP20",
            "hsn": "84833000", "price": "100", "moq": "20", "lead_days": "4", "stock_qty": "300",
        })
        self.assertIn("msg=saved", res.url)
        item = self.env["os.seller.listing"].search([("part_number", "=", "SB-SP20")])
        self.assertEqual((item.seller_id, item.state, item.buyer_price), (self.shop, "review", 115.0))
        self.assertFalse(item.product_tmpl_id, "not on the shop until we review it")

        # many by CSV, one bad row
        csv_body = ("part_number,name,brand,hsn,price,moq,lead_days,stock,description\n"
                    "SB-6204,Ball bearing 6204-2RS,SKF,84821011,78,10,2,500,sealed\n"
                    "SB-BAD,Bad HSN item,,12,50,1,1,1,\n"
                    "SB-SP20,Spacer sleeve EN8 Ø20,,84833000,96,20,4,280,\n").encode()
        res = self.url_open("/my/catalogue/upload", data={"csrf_token": self.csrf_token()},
                            files={"csv_file": ("cat.csv", csv_body, "text/csv")})
        self.assertIn("count=1-1-1", res.url)
        self.assertEqual(item.price, 96.0, "re-upload updates price")
        tmpl_csv = self.url_open("/my/catalogue/template.csv")
        self.assertIn("part_number,name,brand,hsn", tmpl_csv.text)

        # we review and publish
        item.action_approve()
        tmpl = item.product_tmpl_id
        self.assertTrue(tmpl.is_published)
        self.assertEqual(tmpl.list_price, 110.4)
        self.assertEqual(tmpl.l10n_in_hsn_code, "84833000")
        self.assertEqual(tmpl.seller_ids.partner_id, self.shop)
        self.assertEqual(tmpl.seller_ids.price, 96.0)

        # stock and price change from the list go live at once; name change goes back to review
        res = self.url_open("/my/catalogue/%s/stock" % item.id, data={
            "csrf_token": self.csrf_token(), "stock_qty": "250", "price": "90"})
        self.assertIn("msg=stock", res.url)
        self.assertEqual((item.stock_qty, item.state, tmpl.list_price), (250.0, "live", 103.5))
        self.assertEqual(tmpl.os_seller_stock, 250.0)

        # buyer sees stock on the product page
        self.authenticate(None, None)
        page = self.url_open(tmpl.website_url)
        self.assertIn("In stock: 250", page.text)

        # a buyer order becomes a draft PO to the shop and lowers stock
        buyer = self.env["res.partner"].create({"name": "Deccan Motion Systems"})
        so = self.env["sale.order"].create({
            "partner_id": buyer.id,
            "order_line": [Command.create({"product_id": tmpl.product_variant_id.id, "product_uom_qty": 40})],
        })
        so.action_confirm()
        po = self.env["purchase.order"].search([("origin", "=", so.name)])
        self.assertEqual((po.partner_id, po.state, po.order_line.price_unit, po.order_line.product_qty),
                         (self.shop, "draft", 90.0, 40.0))
        self.assertEqual(item.stock_qty, 210.0)

        # another shop cannot touch this item; a plain buyer has no catalogue
        self.authenticate("othershop", "othershop")
        self.url_open("/my/catalogue/%s/stock" % item.id, data={"csrf_token": self.csrf_token(), "stock_qty": "0"})
        self.assertEqual(item.stock_qty, 210.0)
        self.authenticate("plainbuyer", "plainbuyer")
        res = self.url_open("/my/catalogue")
        self.assertNotIn("Your catalogue", res.text)

        # shop edits the name: back to review and off the shop
        self.authenticate("shopseller", "shopseller")
        self.url_open("/my/catalogue/save", data={
            "csrf_token": self.csrf_token(), "item_id": str(item.id), "name": "Spacer sleeve EN8 Ø20 × 30",
            "part_number": "SB-SP20", "hsn": "84833000", "price": "90"})
        self.assertEqual(item.state, "review")
        self.assertFalse(tmpl.is_published)

    def test_public_price_list(self):
        item = self.env["os.seller.listing"].create({
            "seller_id": self.shop.id, "name": "Hex bolt M10x40 8.8", "part_number": "SB-HB1040",
            "hsn": "73181500", "price": 6.0, "stock_qty": 1200, "lead_days": 1})
        item.action_approve()
        hidden = self.env["os.seller.listing"].create({
            "seller_id": self.shop.id, "name": "Hex bolt M12 not reviewed", "part_number": "SB-HB12",
            "hsn": "73181500", "price": 9.0})
        res = self.url_open("/site/v1/prices?q=hex bolt")
        data = res.json()
        names = [i["name"] for i in data["items"]]
        self.assertIn("Hex bolt M10x40 8.8", names)
        self.assertNotIn(hidden.name, names)
        row = data["items"][names.index("Hex bolt M10x40 8.8")]
        self.assertEqual((row["price"], row["stock"], row["ships_in"], row["hsn"]), (6.9, 1200.0, 1, "73181500"))
        self.assertTrue(row["url"].startswith("http"))
        self.assertIn("max-age", res.headers["Cache-Control"])
