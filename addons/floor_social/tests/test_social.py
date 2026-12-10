# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..models import linkedin

PUBLISH = "odoo.addons.floor_social.models.social_post.linkedin.publish"


class FakeResponse:
    def __init__(self, status=201, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload


@tagged("post_install", "-at_install")
class TestSocial(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.publisher = new_test_user(cls.env, "social_publisher", groups="floor_social.group_manager")
        cls.writer = new_test_user(cls.env, "social_writer", groups="floor_social.group_user")
        soon = fields.Datetime.now() + timedelta(days=30)
        Account = cls.env["floor.social.account"]
        cls.profile = Account.create(
            {"name": "Asha", "urn": "urn:li:person:abc", "access_token": "tok-1", "token_expires": soon}
        )
        cls.page = Account.create(
            {"name": "Acme Works", "kind": "page", "urn": "urn:li:organization:42", "access_token": "tok-1", "token_expires": soon}
        )

    def _post(self, user=None, **values):
        values = {"message": "Hello #Hosur", "account_ids": [(6, 0, (self.profile | self.page).ids)], **values}
        return self.env["floor.social.post"].with_user(user or self.publisher).create(values)

    def test_text_is_escaped_and_hashtags_kept(self):
        self.assertEqual(linkedin.commentary("Go (now) #CNC_shop a_b"), "Go \\(now\\) {hashtag|\\#|CNC_shop} a\\_b")
        self.assertEqual(linkedin.commentary("C# and 50% @ 3*2"), "C\\# and 50% \\@ 3\\*2")

    def test_publish_now_goes_to_every_account(self):
        post = self._post()
        with patch(PUBLISH, side_effect=["urn:li:share:1", "urn:li:share:2"]) as publish:
            post.action_publish_now()
        self.assertEqual(post.state, "posted")
        self.assertTrue(post.published_at)
        self.assertEqual(publish.call_count, 2)
        self.assertEqual({call.args[2] for call in publish.call_args_list}, {"urn:li:person:abc", "urn:li:organization:42"})
        self.assertEqual(post.result_ids.mapped("url")[0], "https://www.linkedin.com/feed/update/urn:li:share:1/")

    def test_one_failure_is_reported_and_retry_skips_what_went_out(self):
        post = self._post()
        with patch(PUBLISH, side_effect=["urn:li:share:1", linkedin.LinkedInError("LinkedIn refused to publish the post (403).")]):
            post.action_publish_now()
        self.assertEqual(post.state, "failed")
        self.assertEqual(post.result_ids.mapped("state"), ["posted", "failed"])
        with patch(PUBLISH, return_value="urn:li:share:2") as publish:
            post.action_publish_now()
        self.assertEqual(publish.call_count, 1, "the account that already has the post is not sent it twice")
        self.assertEqual(post.state, "posted")
        self.assertEqual(post.result_ids.mapped("state"), ["posted", "posted"])

    def test_scheduled_post_goes_out_when_due_and_not_before(self):
        post = self._post(scheduled_at=fields.Datetime.now() + timedelta(hours=2))
        post.action_schedule()
        self.assertEqual(post.state, "scheduled")
        with patch(PUBLISH, return_value="urn:li:share:9") as publish:
            self.env["floor.social.post"]._cron_publish_due()
            self.assertEqual(publish.call_count, 0)
            post.sudo().scheduled_at = fields.Datetime.now() - timedelta(minutes=1)
            self.env["floor.social.post"]._cron_publish_due()
        self.assertEqual(post.state, "posted")

    def test_scheduling_needs_a_future_time(self):
        with self.assertRaises(UserError):
            self._post().action_schedule()
        with self.assertRaises(UserError):
            self._post(scheduled_at=fields.Datetime.now() - timedelta(hours=1)).action_schedule()

    def test_writer_drafts_but_cannot_publish_or_schedule(self):
        post = self._post(user=self.writer, scheduled_at=fields.Datetime.now() + timedelta(days=1))
        with self.assertRaises(UserError), patch(PUBLISH) as publish:
            post.action_publish_now()
        self.assertFalse(publish.called)
        with self.assertRaises(UserError):
            post.action_schedule()
        self.assertEqual(post.state, "draft")

    def test_expired_account_blocks_publishing(self):
        self.page.token_expires = fields.Datetime.now() - timedelta(days=1)
        with self.assertRaises(UserError), patch(PUBLISH) as publish:
            self._post().action_publish_now()
        self.assertFalse(publish.called)

    def test_token_is_hidden_from_publishers(self):
        with self.assertRaises(AccessError):
            self.profile.with_user(self.publisher).read(["access_token"])
        self.assertNotIn("access_token", self.profile.with_user(self.publisher).read()[0])

    def test_post_longer_than_linkedin_allows_is_refused(self):
        with self.assertRaises(ValidationError):
            self._post(message="x" * 3001)

    def test_publish_request_shape(self):
        sent = {}

        def fake_post(url, **kwargs):
            sent.update(url=url, **kwargs)
            return FakeResponse(201, headers={"x-restli-id": "urn:li:share:77"})

        with patch("odoo.addons.floor_social.models.linkedin.requests.post", fake_post):
            result = linkedin.publish("tok", None, "urn:li:person:abc", "Hi (all)")
        self.assertEqual(result, "urn:li:share:77")
        self.assertEqual(sent["url"], "https://api.linkedin.com/rest/posts")
        self.assertEqual(sent["headers"]["LinkedIn-Version"], linkedin.DEFAULT_VERSION)
        self.assertEqual(sent["headers"]["X-Restli-Protocol-Version"], "2.0.0")
        self.assertEqual(sent["json"]["author"], "urn:li:person:abc")
        self.assertEqual(sent["json"]["commentary"], "Hi \\(all\\)")
        self.assertEqual(sent["json"]["lifecycleState"], "PUBLISHED")
        self.assertNotIn("content", sent["json"])

    def test_refusal_from_linkedin_becomes_a_readable_error(self):
        refuse = lambda url, **kwargs: FakeResponse(403, {"message": "Not enough permissions"})  # noqa: E731
        with patch("odoo.addons.floor_social.models.linkedin.requests.post", refuse):
            with self.assertRaisesRegex(linkedin.LinkedInError, "403.*Not enough permissions"):
                linkedin.publish("tok", None, "urn:li:person:abc", "Hi")
