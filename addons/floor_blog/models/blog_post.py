# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import re
import secrets

from lxml import html as lxml_html
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import html2plaintext

SITE = "https://www.ordershed.com"
IMAGE_ID = re.compile(r"/web/image/(\d+)")
KEEP_TAGS = {
    "p", "h2", "h3", "h4", "ul", "ol", "li", "a", "b", "strong", "i", "em", "u", "s", "sub", "sup", "br", "hr",
    "blockquote", "code", "pre", "img", "figure", "figcaption", "table", "thead", "tbody", "tr", "th", "td",
}
DROP_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "svg", "video", "audio"}
KEEP_ATTRS = {"a": {"href"}, "img": {"src", "alt"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}}
BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "blockquote", "pre", "figure", "hr", "section"}
RESERVED = {"preview"}


class BlogPost(models.Model):
    _name = "floor.blog.post"
    _description = "Blog post"
    _inherit = ["mail.thread"]
    _order = "publish_date desc, id desc"

    name = fields.Char("Title", required=True, tracking=True)
    slug = fields.Char("Web address", copy=False, index=True, help="The last part of the post's link. Fixed once the post is live.")
    topic = fields.Selection(
        [("buying", "Buying parts"), ("spares", "Machine spares"), ("import", "Import and export"),
         ("making", "Making parts"), ("news", "News")],
        default="buying", required=True)
    summary = fields.Text("Short summary", help="One or two sentences. Shown on the blog page and in Google results.")
    summary_length = fields.Integer(compute="_compute_summary_length")
    byline = fields.Char("Written by", default="OrderShed team")
    cover = fields.Image("Cover photo", max_width=1600, max_height=1200)
    cover_alt = fields.Char("What the photo shows")
    body = fields.Html("Post", sanitize=True, strip_style=True)
    state = fields.Selection([("draft", "Draft"), ("live", "Published")], default="draft", required=True, copy=False, tracking=True)
    publish_date = fields.Datetime("Publish on", copy=False, help="Leave empty to publish straight away, or pick a later time.")
    preview_key = fields.Char(copy=False, groups="floor_blog.group_user", default=lambda self: secrets.token_urlsafe(24))
    is_waiting = fields.Boolean(compute="_compute_is_waiting")
    url = fields.Char("Link", compute="_compute_url")

    _slug_unique = models.Constraint("UNIQUE(slug)", "Another post already uses this web address.")

    @api.depends("summary")
    def _compute_summary_length(self):
        for post in self:
            post.summary_length = len(post.summary or "")

    @api.depends("state", "publish_date")
    def _compute_is_waiting(self):
        now = fields.Datetime.now()
        for post in self:
            post.is_waiting = post.state == "live" and bool(post.publish_date) and post.publish_date > now

    @api.depends("slug")
    def _compute_url(self):
        site = self._site()
        for post in self:
            post.url = "%s/blog/%s/" % (site, post.slug) if post.slug else False

    @api.model
    def _site(self):
        return (self.env["ir.config_parameter"].sudo().get_str("floor_blog.site") or SITE).rstrip("/")

    # ---- saving ---------------------------------------------------------------------------
    def _free_slug(self, text):
        base = self.env["ir.http"]._slugify(text or "", max_length=70).strip("-") or "post"
        if base in RESERVED:
            base += "-post"
        slug, n = base, 2
        while self.sudo().search_count([("slug", "=", slug), ("id", "not in", self.ids)]):
            slug, n = "%s-%d" % (base, n), n + 1
        return slug

    def _check_publisher(self):
        if not self.env.su and not self.env.user.has_group("floor_blog.group_manager"):
            raise AccessError(_("Only a blog publisher can change what is on the website."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("state", "draft") != "draft":
                self._check_publisher()
            vals["slug"] = self._free_slug(vals.get("slug") or vals.get("name"))
        posts = super().create(vals_list)
        posts._claim_images()
        return posts

    def write(self, vals):
        if "state" in vals or any(post.state == "live" for post in self):
            self._check_publisher()
        if "slug" in vals:
            for post in self:
                if post.state == "live" and vals["slug"] != post.slug:
                    raise UserError(_("The web address is fixed while the post is live, so existing links keep working."))
            self.ensure_one()
            vals = dict(vals, slug=self._free_slug(vals["slug"] or vals.get("name") or self.name))
        res = super().write(vals)
        if "body" in vals:
            self._claim_images()
        return res

    def _claim_images(self):
        """Pictures added before the first save belong to no record yet: tie them to their post."""
        for post in self:
            ids = [int(i) for i in IMAGE_ID.findall(str(post.body or ""))]
            if ids:
                self.env["ir.attachment"].sudo().search([
                    ("id", "in", ids), ("res_model", "=", self._name), ("res_id", "in", (0, False)),
                    ("create_uid", "=", self.env.uid),
                ]).write({"res_id": post.id})

    # ---- buttons --------------------------------------------------------------------------
    def action_publish(self):
        self._check_publisher()
        for post in self:
            missing = [label for ok, label in (
                (post.summary, _("a short summary")), (post.cover, _("a cover photo")),
                (post.cover_alt, _("what the photo shows")), (html2plaintext(post.body or "").strip(), _("the post itself")),
            ) if not ok]
            if missing:
                raise UserError(_("Before publishing, add: %s.", ", ".join(missing)))
            post.write({"state": "live", "publish_date": post.publish_date or fields.Datetime.now()})

    def action_unpublish(self):
        self.write({"state": "draft"})

    def action_preview(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "target": "new",
                "url": "%s/blog/preview/?t=%s" % (self._site(), self.preview_key)}

    def action_open(self):
        self.ensure_one()
        return {"type": "ir.actions.act_url", "target": "new", "url": self.url}

    # ---- what the website gets ------------------------------------------------------------
    @api.model
    def _live_domain(self):
        return [("state", "=", "live"), ("publish_date", "<=", fields.Datetime.now())]

    def _image_src(self, attachment_id=None, preview=False):
        src = "/api/floor/blog-image/?post=%d" % self.id
        if attachment_id:
            src += "&id=%d" % attachment_id
        else:
            src += "&v=%d" % int(self.write_date.timestamp())
        return src + ("&t=%s" % self.sudo().preview_key if preview else "")

    def _own_images(self):
        ids = {int(i) for i in IMAGE_ID.findall(str(self.body or ""))}
        return self.env["ir.attachment"].sudo().search([
            ("id", "in", list(ids)), ("res_model", "=", self._name), ("res_id", "=", self.id), ("mimetype", "=like", "image/%"),
        ])

    def _site_body(self, preview=False):
        """The post as plain, safe HTML: known tags only, pictures through the website's own address."""
        if not self.body:
            return ""
        root = lxml_html.fragment_fromstring(str(self.body), create_parent="div")
        own = set(self._own_images().ids)
        for el in list(root.iterdescendants()):
            if not isinstance(el.tag, str) or el.tag in DROP_TAGS:
                el.drop_tree()
                continue
            if el.tag == "h1":
                el.tag = "h2"
            if el.tag in ("h5", "h6"):
                el.tag = "h4"
            # the editor writes each paragraph as a div; one that only holds other blocks is just a wrapper
            if el.tag == "div" and el.getparent().tag != "li" and not any(child.tag in BLOCKS for child in el):
                el.tag = "p"
            if el.tag == "img":
                found = IMAGE_ID.search(el.get("src") or "")
                if not found or int(found.group(1)) not in own:
                    el.drop_tree()
                    continue
                el.set("src", self._image_src(int(found.group(1)), preview))
            elif el.tag not in KEEP_TAGS:
                el.drop_tag()
                continue
            for attr in list(el.attrib):
                if attr not in KEEP_ATTRS.get(el.tag, ()):
                    del el.attrib[attr]
            if el.tag == "a" and not re.match(r"(https?://|/(?!/)|mailto:|tel:|#)", el.get("href") or ""):
                el.drop_tag()
        for el in list(root.iter("p")):
            if not el.text_content().strip() and el.find(".//img") is None:
                el.drop_tree()
        out = lxml_html.tostring(root, encoding="unicode")
        return Markup(out[len("<div>"):-len("</div>")])

    def _site_card(self, preview=False):
        words = len(html2plaintext(self.body or "").split())
        return {
            "slug": self.slug, "title": self.name, "summary": self.summary or "", "byline": self.byline or "",
            "topic": dict(self._fields["topic"].selection).get(self.topic, ""),
            "date": (self.publish_date or self.write_date).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "updated": self.write_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "minutes": max(1, round(words / 200)),
            "cover": self._image_src(preview=preview) if self.cover else "", "cover_alt": self.cover_alt or "",
        }
