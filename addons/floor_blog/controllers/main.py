# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What the public website reads. No login; only published posts, or one draft with its preview key.

    GET /site/v1/posts                      every published post, newest first, without the text
    GET /site/v1/post?slug=<slug>           one published post
    GET /site/v1/post?t=<preview key>       one post in any state, for the Preview button
    GET /site/v1/blog-image?post=<id>       its cover; with &id=<id>, a picture inside it
"""

import json

from odoo import http
from odoo.http import request
from odoo.tools import consteq

IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")
MAX_POSTS = 200


def _reply(payload, status=200):
    headers = [("Content-Type", "application/json"), ("Cache-Control", "no-store")]
    return request.make_response(json.dumps(payload), headers=headers, status=status)


def _number(value):
    return int(value) if value and value.isdecimal() and len(value) < 10 else 0


class FloorBlog(http.Controller):
    def _by_key(self, key):
        Post = request.env["floor.blog.post"].sudo()
        return Post.search([("preview_key", "=", key)], limit=1) if key and len(key) >= 20 else Post

    @http.route("/site/v1/posts", type="http", auth="public", methods=["GET"], csrf=False, save_session=False, readonly=True)
    def posts(self, **kw):
        Post = request.env["floor.blog.post"].sudo()
        return _reply({"ok": True, "posts": [p._site_card() for p in Post.search(Post._live_domain(), limit=MAX_POSTS)]})

    @http.route("/site/v1/post", type="http", auth="public", methods=["GET"], csrf=False, save_session=False, readonly=True)
    def post(self, slug="", t="", **kw):
        Post = request.env["floor.blog.post"].sudo()
        post = self._by_key(t) if t else Post.search([("slug", "=", slug)] + Post._live_domain(), limit=1)
        if not post:
            return _reply({"ok": False, "error": "No such post."}, 404)
        return _reply({"ok": True, "post": dict(post._site_card(bool(t)), body=str(post._site_body(bool(t))))})

    @http.route("/site/v1/blog-image", type="http", auth="public", methods=["GET"], csrf=False, save_session=False, readonly=True)
    def image(self, post="", id="", t="", **kw):
        Post = request.env["floor.blog.post"].sudo()
        record = Post.browse(_number(post)).exists()
        if record and t:
            allowed = consteq(record.preview_key or "", t)
        else:
            allowed = bool(record) and bool(record.filtered_domain(Post._live_domain()))
        if not allowed:
            return request.not_found()
        if id:
            data = record._own_images().filtered(lambda a: a.id == _number(id)).raw
        else:
            data = record.cover
        if not data or data.mimetype not in IMAGE_TYPES:
            return request.not_found()
        cache = "no-store" if t else "public, max-age=3600, s-maxage=86400"
        return request.make_response(data.content, headers=[
            ("Content-Type", data.mimetype), ("Cache-Control", cache), ("X-Content-Type-Options", "nosniff")])
