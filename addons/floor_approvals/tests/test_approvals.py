# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged
from odoo.tests.common import TransactionCase

PAST = timedelta(hours=1)


@tagged("post_install", "-at_install")
class TestFloorApprovals(TransactionCase):
    _test_user_groups = ()

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=False, mail_notrack=True))
        cls.company = cls.env.company
        user_groups = "purchase.group_purchase_user,sales_team.group_sale_salesman_all_leads"
        cls.buyer = new_test_user(cls.env, login="fa_buyer", name="Buyer", groups=user_groups)
        cls.manager = new_test_user(cls.env, login="fa_manager", name="Manager", groups=user_groups)
        cls.cover = new_test_user(cls.env, login="fa_cover", name="Cover", groups=user_groups)
        cls.owner = new_test_user(cls.env, login="fa_owner", name="Owner", groups=user_groups)
        cls.company.write(
            {
                "floor_approval_owner_id": cls.owner.id,
                "floor_block_self_approval": True,
                "floor_reject_reason_required": True,
                "floor_approval_tolerance": 10.0,
            }
        )
        cls.vendor = cls.env["res.partner"].create({"name": "Steel Vendor", "email": "vendor@example.com"})
        cls.product = cls.env["product.product"].create({"name": "MS plate", "type": "consu"})
        cls.po_model = cls.env["ir.model"]._get("purchase.order")
        cls.so_model = cls.env["ir.model"]._get("sale.order")
        Rule = cls.env["tier.definition"]
        # rules a factory already has must not change what these tests expect
        Rule.search([("model", "in", ("purchase.order", "sale.order"))]).write({"active": False})
        common = {
            "review_type": "individual",
            "approve_sequence": True,
            "notify_on_pending": True,
            "notify_on_accepted": True,
            "notify_on_rejected": True,
            "floor_remind_after_hours": 24,
            "floor_escalate_after_hours": 48,
            "floor_working_hours_only": False,
        }
        # the highest sequence is asked first
        cls.rule_manager = Rule.create(
            dict(common, name="PO 50k: manager", model_id=cls.po_model.id, reviewer_id=cls.manager.id,
                 floor_min_amount=50000, sequence=20)
        )
        cls.rule_owner = Rule.create(
            dict(common, name="PO 1 lakh: owner", model_id=cls.po_model.id, reviewer_id=cls.owner.id,
                 floor_min_amount=100000, sequence=10)
        )

    # ------------------------------------------------------------------ helpers

    def po(self, amount, user=None, **vals):
        order = self.env["purchase.order"].with_user(user or self.buyer).create(
            dict(
                {
                    "partner_id": self.vendor.id,
                    "order_line": [
                        Command.create(
                            {"product_id": self.product.id, "product_qty": 1, "price_unit": amount, "tax_ids": False}
                        )
                    ],
                },
                **vals,
            )
        )
        self.assertAlmostEqual(order.amount_total, amount)
        return order

    def ask(self, order, user=None):
        order.with_user(user or self.buyer).request_validation()
        order.invalidate_recordset()
        return order.review_ids

    def approve(self, order, user):
        order.with_user(user).validate_tier()
        order.invalidate_recordset()

    def run_follow_up(self):
        self.env["tier.review"]._cron_floor_follow_up()
        self.env.invalidate_all()

    # ------------------------------------------------------------------ rules by amount

    def test_01_below_the_amount_needs_no_approval(self):
        order = self.po(10000)
        self.assertFalse(order.need_validation)
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_02_amount_rule_blocks_until_approved(self):
        order = self.po(60000)
        with self.assertRaisesRegex(ValidationError, "needs approval before this step"), self.env.cr.savepoint():
            order.with_user(self.buyer).button_confirm()
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        reviews = self.ask(order)
        with self.assertRaisesRegex(ValidationError, "still waiting for approval"):
            order.with_user(self.buyer).button_confirm()
        self.assertEqual(reviews.definition_id, self.rule_manager)
        self.assertEqual(reviews.status, "pending")
        self.assertEqual(reviews.reviewer_ids, self.manager)
        self.assertTrue(reviews.pending_since and reviews.remind_at and reviews.escalate_at)
        self.assertIn("Manager", order.floor_status_note)
        self.approve(order, self.manager)
        self.assertEqual(order.validation_status, "validated")
        self.assertAlmostEqual(order.review_ids.approved_amount, 60000)
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_03_exactly_the_amount_counts(self):
        self.assertTrue(self.po(50000).need_validation)
        self.assertFalse(self.po(49999.99).need_validation)

    def test_04_two_levels_in_order(self):
        order = self.po(200000)
        reviews = self.ask(order)
        first = reviews.filtered(lambda r: r.definition_id == self.rule_manager)
        second = reviews.filtered(lambda r: r.definition_id == self.rule_owner)
        self.assertEqual((first.status, second.status), ("pending", "waiting"))
        self.assertFalse(second.pending_since)
        # the owner cannot jump the queue
        self.approve(order, self.owner)
        self.assertEqual((first.status, second.status), ("pending", "waiting"))
        self.approve(order, self.manager)
        self.assertEqual((first.status, second.status), ("approved", "pending"))
        self.assertTrue(second.pending_since and second.escalate_at)
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).button_confirm()
        self.approve(order, self.owner)
        self.assertEqual(order.validation_status, "validated")
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_06_confirming_first_does_not_open_every_level(self):
        """Pressing Confirm asks for approval by itself; only the first level may open."""
        order = self.po(200000)
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).button_confirm()
        reviews = self.ask(order)
        first = reviews.filtered(lambda r: r.definition_id == self.rule_manager)
        second = reviews - first
        self.assertEqual((first.status, second.status), ("pending", "waiting"))
        self.assertFalse(second.escalate_at)

    def test_05_foreign_currency_is_converted(self):
        currency = self.env["res.currency"].create({"name": "FAX", "symbol": "F", "rounding": 0.01})
        self.env["res.currency.rate"].create(
            {"currency_id": currency.id, "name": "2020-01-01", "rate": 0.01, "company_id": self.company.id}
        )
        order = self.po(600, currency_id=currency.id)  # 600 FAX = 60,000 in company currency
        self.assertAlmostEqual(order._floor_amount(), 60000)
        self.assertTrue(order.need_validation)

    # ------------------------------------------------------------------ each company's own levels

    def test_07_five_levels_in_order(self):
        people = self.manager | self.cover | self.owner
        extra = [
            new_test_user(self.env, login=f"fa_level{i}", name=f"Level {i}", groups="purchase.group_purchase_user")
            for i in (1, 2)
        ]
        chain = [extra[0], extra[1], self.manager, self.cover, self.owner]
        (self.rule_manager | self.rule_owner).active = False
        for position, person in enumerate(chain):
            self.env["tier.definition"].create(
                {
                    "name": f"Level {position + 1}",
                    "model_id": self.po_model.id,
                    "review_type": "individual",
                    "reviewer_id": person.id,
                    "floor_min_amount": 10000 * (position + 1),
                    "approve_sequence": True,
                    "floor_order": position + 1,
                }
            )
        self.assertTrue(people)
        small = self.po(25000)  # only the first two levels apply
        self.assertEqual(len(self.ask(small)), 2)
        order = self.po(80000)
        reviews = self.ask(order).sorted("sequence")
        self.assertEqual(reviews.mapped("name"), [f"Level {n}" for n in range(1, 6)])
        for position, person in enumerate(chain):
            self.assertEqual(
                reviews.mapped("status"), ["approved"] * position + ["pending"] + ["waiting"] * (4 - position)
            )
            # nobody further down the chain can jump ahead
            for later in chain[position + 1:]:
                self.approve(order, later)
            self.assertEqual(reviews[position].status, "pending")
            self.approve(order, person)
        self.assertEqual(order.validation_status, "validated")
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_08_dragging_a_rule_up_asks_it_first(self):
        order = self.po(200000)
        reviews = self.ask(order).sorted("sequence")
        self.assertEqual(reviews.mapped("definition_id"), self.rule_manager | self.rule_owner)
        self.assertEqual(reviews[0].definition_id, self.rule_manager)
        order.restart_validation()
        self.rule_owner.floor_order = 1
        self.rule_manager.floor_order = 2
        reviews = self.ask(order).sorted("sequence")
        self.assertEqual(reviews[0].definition_id, self.rule_owner)
        self.assertEqual(reviews[0].status, "pending")

    def test_09_rule_for_some_vendors_only(self):
        other = self.env["res.partner"].create({"name": "Trusted vendor"})
        self.rule_manager.floor_partner_ids = self.vendor
        self.assertTrue(self.po(60000).need_validation)
        self.assertFalse(self.po(60000, partner_id=other.id).need_validation)

    def test_09b_rule_for_some_item_categories_only(self):
        capital = self.env["product.category"].create({"name": "Capital items"})
        machines = self.env["product.category"].create({"name": "Machines", "parent_id": capital.id})
        lathe = self.env["product.product"].create({"name": "Lathe", "type": "consu", "categ_id": machines.id})
        self.rule_manager.write({"floor_product_categ_ids": [Command.set(capital.ids)], "floor_min_amount": 0})
        self.assertFalse(self.po(60000).need_validation)
        order = self.po(60000)
        order.with_user(self.buyer).write(
            {"order_line": [Command.create({"product_id": lathe.id, "product_qty": 1, "price_unit": 5, "tax_ids": False})]}
        )
        order.invalidate_recordset()
        self.assertTrue(order.need_validation, "a line in a category under the chosen one counts")

    def test_09c_rule_for_some_departments_only(self):
        stores = self.env["hr.department"].create({"name": "Stores"})
        toolroom = self.env["hr.department"].create({"name": "Tool room"})
        self.env["hr.employee"].create({"name": "Buyer", "user_id": self.buyer.id, "department_id": stores.id})
        self.rule_manager.floor_department_ids = toolroom
        self.assertFalse(self.po(60000).need_validation)
        self.rule_manager.floor_department_ids = stores | toolroom
        self.assertTrue(self.po(60000).need_validation)

    def test_09d_the_makers_manager_approves(self):
        boss = self.env["hr.employee"].create({"name": "Cover", "user_id": self.cover.id})
        self.env["hr.employee"].create({"name": "Buyer", "user_id": self.buyer.id, "parent_id": boss.id})
        self.rule_manager.write({"review_type": "floor_manager", "reviewer_id": False})
        order = self.po(60000)
        review = self.ask(order)
        self.assertEqual(review.reviewer_ids, self.cover)
        self.approve(order, self.manager)
        self.assertEqual(review.status, "pending")
        self.approve(order, self.cover)
        self.assertEqual(review.status, "approved")
        # somebody with no manager on record: it goes to the final approver, not nowhere
        review = self.ask(self.po(60000, user=self.manager), self.manager)
        self.assertEqual(review.reviewer_ids, self.owner)
        self.assertEqual(review.escalation_level, "escalated")

    def test_09e_two_of_three_must_approve(self):
        third = new_test_user(self.env, login="fa_third", name="Third", groups="purchase.group_purchase_user")
        group = self.env["res.groups"].create(
            {"name": "FA committee", "user_ids": [Command.set((self.manager | self.cover | third).ids)]}
        )
        self.rule_manager.write(
            {"review_type": "group", "reviewer_id": False, "reviewer_group_id": group.id, "floor_min_approvals": 2}
        )
        order = self.po(60000)
        review = self.ask(order)
        self.approve(order, self.manager)
        self.assertEqual(review.status, "pending")
        self.assertEqual(review.approved_by_ids, self.manager)
        self.assertNotIn(self.manager, review.reviewer_ids)
        self.assertIn("1 of 2 approvals given", order.floor_status_note)
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).button_confirm()
        # the same person cannot give the second approval
        self.approve(order, self.manager)
        self.assertEqual(review.status, "pending")
        self.approve(order, third)
        self.assertEqual(review.status, "approved")
        self.assertEqual(review.approved_by_ids, self.manager | third)
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_09f_one_approval_of_two_is_lost_when_the_order_changes(self):
        group = self.env["res.groups"].create(
            {"name": "FA committee", "user_ids": [Command.set((self.manager | self.cover).ids)]}
        )
        self.rule_manager.write(
            {"review_type": "group", "reviewer_id": False, "reviewer_group_id": group.id, "floor_min_approvals": 2}
        )
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).order_line.price_unit = 61000
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        review = self.ask(order)
        self.assertFalse(review.approved_by_ids)
        self.assertEqual(review.reviewer_ids, self.manager | self.cover)

    def test_09g_several_approvals_need_a_group(self):
        with self.assertRaises(ValidationError):
            self.rule_manager.floor_min_approvals = 2
        with self.assertRaises(ValidationError):
            self.rule_manager.floor_min_approvals = 0

    def test_09h_two_approvals_but_only_one_person_available(self):
        group = self.env["res.groups"].create({"name": "FA small", "user_ids": [Command.set(self.manager.ids)]})
        self.rule_manager.write(
            {"review_type": "group", "reviewer_id": False, "reviewer_group_id": group.id, "floor_min_approvals": 2}
        )
        order = self.po(60000)
        review = self.ask(order)
        self.approve(order, self.manager)
        self.assertEqual(review.status, "pending")
        self.assertEqual(review.reviewer_ids, self.owner)
        self.approve(order, self.owner)
        self.assertEqual(review.status, "approved")

    # ------------------------------------------------------------------ who may approve

    def test_10_maker_cannot_approve_own_document(self):
        order = self.po(60000, user=self.manager)
        review = self.ask(order, self.manager)
        self.assertNotIn(self.manager, review.reviewer_ids)
        # nobody else on the rule, so it goes straight up
        self.assertEqual(review.reviewer_ids, self.owner)
        self.assertEqual(review.escalation_level, "escalated")
        self.approve(order, self.manager)
        self.assertEqual(review.status, "pending")
        with self.assertRaises(ValidationError):
            order.with_user(self.manager).button_confirm()
        self.approve(order, self.owner)
        self.assertEqual(review.status, "approved")

    def test_11_final_approver_may_approve_own_document(self):
        order = self.po(200000, user=self.owner)
        reviews = self.ask(order, self.owner)
        self.approve(order, self.manager)
        self.approve(order, self.owner)
        self.assertEqual(set(reviews.mapped("status")), {"approved"})

    def test_12_four_eyes_rule_can_be_switched_off(self):
        self.company.floor_block_self_approval = False
        order = self.po(60000, user=self.manager)
        review = self.ask(order, self.manager)
        self.assertEqual(review.reviewer_ids, self.manager)
        self.approve(order, self.manager)
        self.assertEqual(review.status, "approved")

    def test_13_approver_confirming_is_an_approval(self):
        order = self.po(60000)
        order.with_user(self.manager).button_confirm()
        self.assertEqual(order.state, "purchase")
        self.assertEqual(order.review_ids.status, "approved")
        self.assertEqual(order.review_ids.done_by, self.manager)

    def test_14_somebody_else_cannot_approve(self):
        order = self.po(60000)
        review = self.ask(order)
        self.approve(order, self.cover)
        self.approve(order, self.buyer)
        self.assertEqual(review.status, "pending")

    def test_15_group_approver_excludes_the_maker(self):
        group = self.env["res.groups"].create(
            {"name": "FA approvers", "user_ids": [Command.set((self.manager | self.cover).ids)]}
        )
        self.rule_manager.write({"review_type": "group", "reviewer_id": False, "reviewer_group_id": group.id})
        order = self.po(60000, user=self.manager)
        review = self.ask(order, self.manager)
        self.assertEqual(review.reviewer_ids, self.cover)
        self.assertEqual(review.escalation_level, "none")
        self.approve(order, self.cover)
        self.assertEqual(review.status, "approved")

    # ------------------------------------------------------------------ away and cover

    def test_20_cover_approves_while_approver_is_away(self):
        self.manager.write(
            {"floor_away_until": fields.Date.today() + timedelta(days=2), "floor_approval_delegate_id": self.cover.id}
        )
        order = self.po(60000)
        review = self.ask(order)
        self.assertEqual(review.reviewer_ids, self.manager | self.cover)
        self.assertEqual(review.escalation_level, "none")
        self.approve(order, self.cover)
        self.assertEqual(review.status, "approved")
        self.assertEqual(review.done_by, self.cover)

    def test_21_away_date_in_the_past_is_ignored(self):
        self.manager.write(
            {"floor_away_until": fields.Date.today() - timedelta(days=1), "floor_approval_delegate_id": self.cover.id}
        )
        review = self.ask(self.po(60000))
        self.assertEqual(review.reviewer_ids, self.manager)

    def test_22_away_without_cover_goes_up_at_once(self):
        self.manager.floor_away_until = fields.Date.today()
        review = self.ask(self.po(60000))
        self.assertEqual(review.escalation_level, "escalated")
        self.assertIn(self.owner, review.reviewer_ids)

    def test_23_cover_who_made_the_document_is_skipped(self):
        self.manager.write(
            {"floor_away_until": fields.Date.today(), "floor_approval_delegate_id": self.buyer.id}
        )
        review = self.ask(self.po(60000))
        self.assertNotIn(self.buyer, review.reviewer_ids)
        self.assertIn(self.owner, review.reviewer_ids)

    def test_24_switched_off_approver_goes_up_at_once(self):
        self.manager.active = False
        review = self.ask(self.po(60000))
        self.assertEqual(review.escalation_level, "escalated")
        self.assertIn(self.owner, review.reviewer_ids)

    def test_25_nobody_can_cover_for_themselves(self):
        with self.assertRaises(ValidationError):
            self.manager.floor_approval_delegate_id = self.manager

    # ------------------------------------------------------------------ reminders and escalation

    def test_30_reminder_then_escalation_then_stuck(self):
        order = self.po(60000)
        review = self.ask(order)
        now = fields.Datetime.now()
        # nothing is due yet
        self.run_follow_up()
        self.assertEqual((review.reminder_count, review.escalation_level), (0, "none"))
        # reminder
        review.remind_at = now - PAST
        messages = len(order.message_ids)
        self.run_follow_up()
        self.assertEqual((review.reminder_count, review.escalation_level), (1, "none"))
        self.assertGreater(review.remind_at, now)
        self.assertEqual(len(order.message_ids), messages + 1)
        # no answer: goes to the final approver
        review.escalate_at = now - PAST
        self.run_follow_up()
        self.assertEqual(review.escalation_level, "escalated")
        self.assertEqual(review.reviewer_ids, self.manager | self.owner)
        self.assertGreater(review.escalate_at, now)
        self.assertEqual(review.status, "pending")
        # still no answer and nobody further up: flagged, never approved
        review.escalate_at = now - PAST
        self.run_follow_up()
        self.assertEqual(review.escalation_level, "stuck")
        self.assertEqual(review.status, "pending")
        self.assertFalse(review.escalate_at)
        self.assertEqual(order.validation_status, "pending")
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).button_confirm()
        # a stuck approval keeps reminding, once a day
        count = review.reminder_count
        review.remind_at = now - PAST
        self.run_follow_up()
        self.assertEqual(review.reminder_count, count + 1)
        self.assertEqual(review.escalation_level, "stuck")
        # and it can still be approved
        self.approve(order, self.owner)
        self.assertEqual(review.status, "approved")
        self.assertFalse(review.remind_at)

    def test_31_named_escalation_person_comes_before_the_owner(self):
        self.rule_manager.floor_escalation_user_id = self.cover
        review = self.ask(self.po(60000))
        review.escalate_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        self.assertEqual(review.reviewer_ids, self.manager | self.cover)
        review.escalate_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        self.assertEqual(review.reviewer_ids, self.manager | self.cover | self.owner)
        self.assertEqual(review.escalation_level, "escalated")

    def test_32_no_final_approver_means_stuck_not_approved(self):
        self.company.floor_approval_owner_id = False
        review = self.ask(self.po(60000))
        review.escalate_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        self.assertEqual(review.escalation_level, "stuck")
        self.assertEqual(review.status, "pending")

    def test_33_escalation_switched_off(self):
        self.rule_manager.write({"floor_escalate_after_hours": 0, "floor_remind_after_hours": 0})
        review = self.ask(self.po(60000))
        self.assertFalse(review.escalate_at)
        self.assertFalse(review.remind_at)

    def test_34_working_hours_only(self):
        review = self.ask(self.po(60000))
        friday_noon = datetime(2026, 12, 4, 6, 30)  # Friday, UTC
        self.assertEqual(review._floor_due(friday_noon, 16), friday_noon + timedelta(hours=16))
        self.rule_manager.floor_working_hours_only = True
        due = review._floor_due(friday_noon, 16)
        self.assertGreater(due, friday_noon + timedelta(hours=48), "the weekend must not count")
        self.assertNotIn(due.weekday(), (5, 6))

    def test_35_answered_reviews_are_left_alone(self):
        order = self.po(60000)
        review = self.ask(order)
        self.approve(order, self.manager)
        self.assertFalse(review.remind_at or review.escalate_at)
        self.run_follow_up()
        self.assertEqual((review.status, review.escalation_level), ("approved", "none"))

    def test_36_one_broken_document_does_not_stop_the_rest(self):
        first = self.ask(self.po(60000))
        second = self.ask(self.po(70000))
        (first | second).write({"escalate_at": fields.Datetime.now() - PAST})
        original = type(first)._floor_follow_up

        def follow_up(review, now):
            if review == first:
                raise RuntimeError("boom")
            return original(review, now)

        with patch.object(type(first), "_floor_follow_up", follow_up), self.assertLogs(
            "odoo.addons.floor_approvals.models.tier_review", level="ERROR"
        ):
            self.run_follow_up()
        self.assertEqual(first.escalation_level, "none")
        self.assertEqual(second.escalation_level, "escalated")

    def test_37_deleted_document_is_cleaned_up(self):
        order = self.po(60000)
        review = self.ask(order)
        review.escalate_at = fields.Datetime.now() - PAST
        self.env.cr.execute("DELETE FROM purchase_order WHERE id = %s", [order.id])
        self.env.invalidate_all()
        self.run_follow_up()
        self.assertFalse(review.exists())

    def test_38_confirmed_another_way_stops_the_follow_up(self):
        order = self.po(60000)
        review = self.ask(order)
        self.env.cr.execute("UPDATE purchase_order SET state = 'purchase' WHERE id = %s", [order.id])
        self.env.invalidate_all()
        review.escalate_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        self.assertEqual(review.escalation_level, "none")
        self.assertFalse(review.escalate_at)

    # ------------------------------------------------------------------ rejecting

    def test_40_rejection_needs_a_reason(self):
        order = self.po(60000)
        review = self.ask(order)
        action = order.with_user(self.manager).reject_tier()
        self.assertEqual(action["res_model"], "comment.wizard")
        with self.assertRaises(UserError):
            order.with_user(self.manager)._rejected_tier(review)
        self.assertEqual(review.status, "pending")
        for blank in ("   ",):
            review.comment = blank
            with self.assertRaises(UserError):
                order.with_user(self.manager)._rejected_tier(review)
        wizard = (
            self.env["comment.wizard"]
            .with_user(self.manager)
            .with_context(**action["context"])
            .create({"comment": "Price is above the last three quotes"})
        )
        wizard.add_comment()
        order.invalidate_recordset()
        self.assertEqual(review.status, "rejected")
        self.assertEqual(review.comment, "Price is above the last three quotes")
        self.assertEqual(order.validation_status, "rejected")
        self.assertEqual(order.floor_status_note, "Manager: Price is above the last three quotes")
        with self.assertRaisesRegex(ValidationError, "was rejected by Manager"):
            order.with_user(self.buyer).button_confirm()

    def test_41_rejection_stops_the_next_level(self):
        order = self.po(200000)
        reviews = self.ask(order)
        first = reviews.filtered(lambda r: r.definition_id == self.rule_manager)
        second = reviews - first
        first.comment = "Wrong vendor"
        order.with_user(self.manager)._rejected_tier(first)
        self.assertEqual((first.status, second.status), ("rejected", "cancel"))
        self.assertFalse(second.pending_since)

    def test_42_fix_after_rejection_and_ask_again(self):
        order = self.po(60000)
        review = self.ask(order)
        review.comment = "Too expensive"
        order.with_user(self.manager)._rejected_tier(review)
        order.with_user(self.buyer).order_line.price_unit = 55000
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        review = self.ask(order)
        self.assertEqual(review.status, "pending")
        self.approve(order, self.manager)
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_43_reason_can_be_made_optional(self):
        self.company.floor_reject_reason_required = False
        order = self.po(60000)
        review = self.ask(order)
        order.with_user(self.manager).reject_tier()
        self.assertEqual(review.status, "rejected")

    # ------------------------------------------------------------------ changing the document

    def test_50_change_after_approval_resets_it(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).order_line.price_unit = 90000
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        self.assertTrue(order.need_validation)
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).button_confirm()

    def test_51_change_while_waiting_resets_it(self):
        order = self.po(60000)
        self.ask(order)
        order.with_user(self.buyer).order_line.product_qty = 2
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)

    def test_52_new_line_and_removed_line_reset_it(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).write(
            {"order_line": [Command.create({"product_id": self.product.id, "product_qty": 1, "price_unit": 500})]}
        )
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).order_line[-1].unlink()
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)

    def test_53_line_added_directly_resets_it(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        self.env["purchase.order.line"].with_user(self.buyer).create(
            {"order_id": order.id, "product_id": self.product.id, "product_qty": 1, "price_unit": 500}
        )
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)

    def test_54_vendor_change_resets_it(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        other = self.env["res.partner"].create({"name": "Another vendor"})
        order.with_user(self.buyer).partner_id = other
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)

    def test_55_harmless_change_keeps_the_approval(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).write({"partner_ref": "Q-118", "note": "Deliver to gate 2"})
        order.with_user(self.buyer).order_line.name = "MS plate 10 mm"
        order.invalidate_recordset()
        self.assertEqual(order.validation_status, "validated")
        order.with_user(self.buyer).button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_56_confirmed_order_small_increase_is_fine(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).button_confirm()
        order.with_user(self.buyer).order_line.price_unit = 65000  # +8.3%
        self.assertAlmostEqual(order.amount_total, 65000)
        order.with_user(self.buyer).order_line.price_unit = 40000  # lower is always fine
        self.assertEqual(order.review_ids.status, "approved")

    def test_57_confirmed_order_big_increase_is_refused(self):
        order = self.po(60000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).button_confirm()
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).order_line.price_unit = 70000  # +16.7%
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).write(
                {"order_line": [Command.create({"product_id": self.product.id, "product_qty": 1, "price_unit": 9000})]}
            )
        with self.assertRaises(ValidationError):
            self.env["purchase.order.line"].with_user(self.buyer).create(
                {"order_id": order.id, "product_id": self.product.id, "product_qty": 1, "price_unit": 9000}
            )

    def test_58_confirmed_order_growing_into_a_rule_is_refused(self):
        order = self.po(10000)
        order.with_user(self.buyer).button_confirm()
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).order_line.price_unit = 70000
        order.with_user(self.buyer).order_line.price_unit = 45000  # still under every rule

    def test_59_confirmed_order_growing_into_the_next_level_is_refused(self):
        self.company.floor_approval_tolerance = 100
        order = self.po(95000)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).button_confirm()
        with self.assertRaises(ValidationError):  # inside the tolerance, but now the owner's level
            order.with_user(self.buyer).order_line.price_unit = 120000

    def test_60_rule_added_later_does_not_block_old_orders(self):
        self.rule_manager.active = False
        self.rule_owner.active = False
        order = self.po(60000)
        order.with_user(self.buyer).button_confirm()
        self.rule_manager.active = True
        order.with_user(self.buyer).order_line.price_unit = 58000
        order.with_user(self.buyer).order_line.price_unit = 62000
        self.assertEqual(order.state, "purchase")

    def test_61_approver_allowed_to_edit_does_not_reset(self):
        self.rule_manager.allow_write_for_reviewer = True
        order = self.po(60000)
        review = self.ask(order)
        order.with_user(self.manager).order_line.price_unit = 58000
        order.invalidate_recordset()
        self.assertEqual(review.exists().status, "pending")

    # ------------------------------------------------------------------ telling people

    def test_70_approver_gets_a_to_do_and_it_goes_away(self):
        activity_type = self.env.ref("floor_approvals.mail_activity_approval")
        order = self.po(200000)
        self.ask(order)
        todo = order.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
        self.assertEqual(todo.user_id, self.manager)
        self.approve(order, self.manager)
        todo = order.activity_ids.filtered(lambda a: a.activity_type_id == activity_type)
        self.assertEqual(todo.user_id, self.owner)
        self.approve(order, self.owner)
        self.assertFalse(order.activity_ids.filtered(lambda a: a.activity_type_id == activity_type))

    def test_73_every_answer_is_in_the_history(self):
        def history(order):
            return " | ".join(order.message_ids.mapped(lambda m: m.body.striptags() if m.body else ""))

        order = self.po(200000)
        self.ask(order)
        self.approve(order, self.manager)
        self.approve(order, self.owner)
        self.assertIn("Approved by Manager (PO 50k: manager).", history(order))
        self.assertIn("Approved by Owner (PO 1 lakh: owner).", history(order))
        approved = order.message_ids.filtered(lambda m: "Approved by Owner" in (m.body or ""))
        self.assertEqual(approved.notification_ids.res_partner_id, self.buyer.partner_id)
        other = self.po(60000)
        review = self.ask(other)
        review.comment = "Wrong grade"
        other.with_user(self.manager)._rejected_tier(review)
        self.assertIn("Rejected by Manager: Wrong grade", history(other))

    def test_71_to_do_goes_away_when_approval_is_reset(self):
        activity_type = self.env.ref("floor_approvals.mail_activity_approval")
        order = self.po(60000)
        self.ask(order)
        order.with_user(self.buyer).order_line.price_unit = 61000
        order.invalidate_recordset()
        self.assertFalse(order.activity_ids.filtered(lambda a: a.activity_type_id == activity_type))

    def test_72_vendor_never_hears_about_approvals(self):
        order = self.po(60000)
        order.message_subscribe(partner_ids=self.vendor.ids)
        review = self.ask(order)
        review.remind_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        review.escalate_at = fields.Datetime.now() - PAST
        self.run_follow_up()
        self.approve(order, self.owner)
        notified = order.message_ids.notification_ids.res_partner_id
        self.assertNotIn(self.vendor, notified)
        self.assertTrue(notified & (self.manager | self.owner).partner_id)

    # ------------------------------------------------------------------ sales orders

    def test_80_sales_order_follows_the_same_rules(self):
        self.env["tier.definition"].create(
            {
                "name": "SO 50k: manager",
                "model_id": self.so_model.id,
                "review_type": "individual",
                "reviewer_id": self.manager.id,
                "floor_min_amount": 50000,
                "approve_sequence": True,
            }
        )
        customer = self.env["res.partner"].create({"name": "Pump maker"})
        order = self.env["sale.order"].with_user(self.buyer).create(
            {
                "partner_id": customer.id,
                "order_line": [
                    Command.create(
                        {"product_id": self.product.id, "product_uom_qty": 1, "price_unit": 60000, "tax_ids": False}
                    )
                ],
            }
        )
        with self.assertRaises(ValidationError):
            order.with_user(self.buyer).action_confirm()
        review = self.ask(order)
        self.assertEqual(review.reviewer_ids, self.manager)
        self.approve(order, self.manager)
        order.with_user(self.buyer).order_line.price_unit = 80000
        order.invalidate_recordset()
        self.assertFalse(order.review_ids)
        self.ask(order)
        self.approve(order, self.manager)
        order.with_user(self.buyer).action_confirm()
        self.assertEqual(order.state, "sale")
