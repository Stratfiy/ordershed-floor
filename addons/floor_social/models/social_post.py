# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import logging

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import config

from . import linkedin

_logger = logging.getLogger(__name__)


class FloorSocialPost(models.Model):
    _name = "floor.social.post"
    _description = "Social post"
    _inherit = ["mail.thread"]
    _order = "scheduled_at desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    message = fields.Text(string="Post", required=True, tracking=True)
    length = fields.Integer(string="Characters", compute="_compute_length")
    image = fields.Binary(string="Picture", attachment=True)
    image_alt = fields.Char(string="Picture description", help="Read out to people who cannot see the picture.")
    account_ids = fields.Many2many("floor.social.account", string="Post to", required=True)
    scheduled_at = fields.Datetime(string="Publish at", tracking=True, copy=False)
    published_at = fields.Datetime(readonly=True, copy=False)
    state = fields.Selection(
        [("draft", "Draft"), ("scheduled", "Scheduled"), ("posted", "Published"), ("failed", "Failed")],
        default="draft",
        required=True,
        readonly=True,
        tracking=True,
        copy=False,
    )
    result_ids = fields.One2many("floor.social.post.result", "post_id", readonly=True, copy=False)
    user_id = fields.Many2one("res.users", string="Written by", default=lambda self: self.env.user, readonly=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)

    @api.depends("message")
    def _compute_name(self):
        for post in self:
            first = (post.message or "").strip().splitlines()[0] if (post.message or "").strip() else ""
            post.name = (first[:60] + "…") if len(first) > 60 else first or "New post"

    @api.depends("message")
    def _compute_length(self):
        for post in self:
            post.length = len(post.message or "")

    @api.constrains("message")
    def _check_length(self):
        for post in self:
            if len(post.message or "") > linkedin.MAX_LENGTH:
                raise ValidationError(
                    f"LinkedIn accepts up to {linkedin.MAX_LENGTH} characters; this post has {len(post.message)}."
                )

    def _require_publisher(self):
        if not self.env.user.has_group("floor_social.group_manager"):
            raise UserError("Only a publisher can schedule or publish posts. Ask them to review this draft.")

    def action_schedule(self):
        self._require_publisher()
        for post in self:
            if not post.scheduled_at:
                raise UserError("Choose a date and time in 'Publish at' first.")
            if post.scheduled_at <= fields.Datetime.now():
                raise UserError("'Publish at' is in the past. Pick a later time, or use Publish now.")
            post._require_live_accounts()
        self.write({"state": "scheduled"})

    def action_draft(self):
        self.filtered(lambda p: p.state in ("scheduled", "failed")).write({"state": "draft"})

    def action_publish_now(self):
        self._require_publisher()
        for post in self:
            post._require_live_accounts()
        self._publish()

    def _require_live_accounts(self):
        self.ensure_one()
        stale = self.account_ids.filtered(lambda a: a.status != "connected")
        if stale:
            raise UserError("Reconnect these accounts first: " + ", ".join(stale.mapped("name")))

    def _publish(self):
        """Send each post to each of its accounts that has not received it yet."""
        version = self.env["ir.config_parameter"].sudo().get_str("floor_social.linkedin_version") or None
        now = fields.Datetime.now
        for post in self:
            if post.state == "posted":
                continue
            image = base64.b64decode(post.image) if post.image else None
            done = post.result_ids.filtered(lambda r: r.state == "posted").mapped("account_id")
            post.result_ids.filtered(lambda r: r.state == "failed").sudo().unlink()
            for account in post.account_ids - done:
                values = {"post_id": post.id, "account_id": account.id}
                try:
                    token = account.sudo().access_token
                    if not token or account.status != "connected":
                        raise linkedin.LinkedInError("This account needs to be reconnected.")
                    external_id = linkedin.publish(token, version, account.urn, post.message, image, post.image_alt)
                    values.update(state="posted", external_id=external_id)
                except linkedin.LinkedInError as error:
                    values.update(state="failed", error=str(error))
                except Exception as error:  # network trouble must not lose the other accounts
                    _logger.exception("Social post %s to %s failed", post.id, account.urn)
                    values.update(state="failed", error=f"Could not reach LinkedIn: {error}")
                self.env["floor.social.post.result"].sudo().create(values)
            failed = post.result_ids.filtered(lambda r: r.state == "failed")
            post.sudo().write(
                {"state": "failed" if failed else "posted", "published_at": False if failed else now()}
            )
            if failed:
                post.sudo().message_post(
                    body="Not published to: " + "; ".join(f"{r.account_id.name} ({r.error})" for r in failed)
                )

    @api.model
    def _cron_publish_due(self):
        due = self.search([("state", "=", "scheduled"), ("scheduled_at", "<=", fields.Datetime.now())], limit=20)
        for post in due:
            post._publish()
            if not config["test_enable"]:
                self.env.cr.commit()  # a post that went out must stay recorded even if a later one fails


class FloorSocialPostResult(models.Model):
    _name = "floor.social.post.result"
    _description = "Where a social post went"
    _order = "id"

    post_id = fields.Many2one("floor.social.post", required=True, ondelete="cascade", index=True)
    account_id = fields.Many2one("floor.social.account", required=True, ondelete="restrict")
    state = fields.Selection([("posted", "Published"), ("failed", "Failed")], required=True)
    external_id = fields.Char(string="LinkedIn post")
    url = fields.Char(string="Link", compute="_compute_url")
    error = fields.Char(string="What went wrong")

    @api.depends("external_id")
    def _compute_url(self):
        for result in self:
            result.url = f"https://www.linkedin.com/feed/update/{result.external_id}/" if result.external_id else False
