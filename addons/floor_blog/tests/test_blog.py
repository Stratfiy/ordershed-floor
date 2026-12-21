# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import io
from datetime import timedelta

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools.binary import BinaryBytes


def photo(colour="navy"):
    out = io.BytesIO()
    Image.new("RGB", (40, 30), colour).save(out, "PNG")
    return out.getvalue()


@tagged("post_install", "-at_install")
class TestBlog(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.boss = new_test_user(cls.env, "blog_boss", groups="floor_blog.group_manager")
        cls.writer = new_test_user(cls.env, "blog_writer", groups="floor_blog.group_user")
        cls.other = new_test_user(cls.env, "blog_other", groups="base.group_user")
        cls.Post = cls.env["floor.blog.post"]

    def draft(self, user=None, **vals):
        values = {"name": "How to measure a bearing", "summary": "Bore, outside, width.", "cover": BinaryBytes(photo()),
                  "cover_alt": "A bearing", "body": "<p>Use a caliper.</p>"}
        return self.Post.with_user(user or self.boss).create(dict(values, **vals))

    def slugs(self):
        return [p["slug"] for p in self.url_open("/site/v1/posts").json()["posts"]]

    def test_draft_is_private_until_published(self):
        post = self.draft()
        self.assertEqual(post.slug, "how-to-measure-a-bearing")
        self.assertNotIn(post.slug, self.slugs())
        self.assertEqual(self.url_open("/site/v1/post?slug=%s" % post.slug).status_code, 404)
        self.assertEqual(self.url_open("/site/v1/blog-image?post=%d" % post.id).status_code, 404)
        post.action_publish()
        self.assertIn(post.slug, self.slugs())
        res = self.url_open("/site/v1/post?slug=%s" % post.slug).json()["post"]
        self.assertIn("Use a caliper.", res["body"])
        self.assertNotIn("preview_key", str(res))
        cover = self.url_open("/site/v1/blog-image?post=%d" % post.id)
        self.assertEqual((cover.status_code, cover.headers["Content-Type"]), (200, "image/png"))
        post.action_unpublish()
        self.assertNotIn(post.slug, self.slugs())
        self.assertEqual(self.url_open("/site/v1/blog-image?post=%d" % post.id).status_code, 404)

    def test_later_date_waits(self):
        post = self.draft(publish_date=fields.Datetime.now() + timedelta(days=2))
        post.action_publish()
        self.assertTrue(post.is_waiting)
        self.assertNotIn(post.slug, self.slugs())
        self.assertEqual(self.url_open("/site/v1/post?slug=%s" % post.slug).status_code, 404)

    def test_preview_needs_its_key(self):
        post = self.draft()
        key = post.preview_key
        self.assertEqual(self.url_open("/site/v1/post?t=%s" % key).json()["post"]["title"], post.name)
        self.assertEqual(self.url_open("/site/v1/blog-image?post=%d&t=%s" % (post.id, key)).status_code, 200)
        for bad in ("", "x", "x" * 32):
            self.assertEqual(self.url_open("/site/v1/post?t=%s" % bad).status_code, 404)
            self.assertEqual(self.url_open("/site/v1/blog-image?post=%d&t=%s" % (post.id, bad)).status_code, 404)

    def test_publish_needs_everything(self):
        for gap in ({"summary": False}, {"cover": False}, {"cover_alt": False}, {"body": "<p><br></p>"}):
            with self.assertRaises(UserError):
                self.draft(**gap).action_publish()

    def test_who_may_do_what(self):
        post = self.draft(self.writer)
        post.with_user(self.writer).write({"summary": "Better."})
        with self.assertRaises(AccessError):
            post.with_user(self.writer).action_publish()
        with self.assertRaises(AccessError):
            post.with_user(self.writer).write({"state": "live"})
        with self.assertRaises(AccessError):
            self.draft(self.writer, state="live")
        post.with_user(self.boss).action_publish()
        with self.assertRaises(AccessError):
            post.with_user(self.writer).write({"body": "<p>changed</p>"})
        with self.assertRaises(AccessError):
            post.with_user(self.other).read(["name"])

    def test_addresses(self):
        first, second = self.draft(), self.draft()
        self.assertNotEqual(first.slug, second.slug)
        self.assertNotEqual(self.draft(name="Preview").slug, "preview")
        first.write({"slug": "My New Address!"})
        self.assertEqual(first.slug, "my-new-address")
        first.action_publish()
        with self.assertRaises(UserError):
            first.write({"slug": "moved"})

    def test_body_is_made_safe(self):
        post = self.draft()
        Att = self.env["ir.attachment"].with_user(self.boss)
        mine = Att.create({"name": "a.png", "raw": photo("red"), "res_model": post._name, "res_id": 0})
        private = self.env["ir.attachment"].create({"name": "secret.png", "raw": photo("green")})
        post.write({"body": (
            '<h1 class="x" style="color:red">Head</h1><p onclick="x()">Hi <a href="javascript:alert(1)">bad</a> '
            '<a href="/quote/">good</a></p><script>alert(1)</script><iframe src="https://x.y"></iframe>'
            '<img src="/web/image/%d-abc/a.png?access_token=t" alt="Red"><img src="/web/image/%d"><img src="https://evil.x/p.gif">'
        ) % (mine.id, private.id)})
        self.assertEqual(mine.res_id, post.id, "a picture added before saving belongs to the post")
        post.action_publish()
        body = self.url_open("/site/v1/post?slug=%s" % post.slug).json()["post"]["body"]
        for bad in ("script", "iframe", "onclick", "style", "class", "javascript", "evil", "/web/image", "<h1", "access_token"):
            self.assertNotIn(bad, body)
        self.assertIn("<h2>Head</h2>", body)
        self.assertIn('href="/quote/"', body)
        self.assertEqual(body.count("<img"), 1)
        self.assertEqual(self.url_open("/site/v1/blog-image?post=%d&id=%d" % (post.id, mine.id)).status_code, 200)
        self.assertEqual(self.url_open("/site/v1/blog-image?post=%d&id=%d" % (post.id, private.id)).status_code, 404)

    def test_editor_paragraphs_stay_apart(self):
        post = self.draft(body='<div data-oe-version="2.0">One.</div><div>Two <b>bold</b>.</div><div><br></div>'
                               "<div><h3>Head</h3><div>Three.</div></div><ul><li><div>Point</div></li></ul>")
        self.assertEqual(post._site_body(), "<p>One.</p><p>Two <b>bold</b>.</p><h3>Head</h3><p>Three.</p><ul><li>Point</li></ul>")

    def test_first_posts_are_live(self):
        for slug in ("what-to-put-in-an-rfq", "find-a-spare-without-a-part-number", "landed-cost-of-an-imported-part"):
            self.assertIn(slug, self.slugs())
            post = self.url_open("/site/v1/post?slug=%s" % slug).json()["post"]
            self.assertTrue(post["cover"] and post["cover_alt"] and post["body"])
