# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import logging
from datetime import timedelta

import pytz
from markupsafe import Markup

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

ACTIVITY_TYPE = "floor_approvals.mail_activity_approval"
OPEN = ("waiting", "pending")


class TierReview(models.Model):
    _inherit = "tier.review"

    pending_since = fields.Datetime(string="Waiting since", readonly=True)
    remind_at = fields.Datetime(string="Next reminder", readonly=True, index=True)
    escalate_at = fields.Datetime(string="Escalates on", readonly=True, index=True)
    reminder_count = fields.Integer(string="Reminders sent", readonly=True)
    escalation_level = fields.Selection(
        [("none", "On time"), ("escalated", "Escalated"), ("stuck", "Nobody is answering")],
        string="Follow-up",
        default="none",
        readonly=True,
        index=True,
    )
    escalation_note = fields.Char(string="Why", readonly=True)
    extra_reviewer_ids = fields.Many2many(
        "res.users",
        "tier_review_floor_extra_reviewer_rel",
        "review_id",
        "user_id",
        string="Added approvers",
        readonly=True,
        help="People added because somebody is away or because nobody answered.",
    )
    approved_by_ids = fields.Many2many(
        "res.users",
        "tier_review_floor_approved_by_rel",
        "review_id",
        "user_id",
        string="Approved so far",
        readonly=True,
        help="When a rule needs several approvals: the people who have given theirs.",
    )
    approvals_needed = fields.Integer(related="definition_id.floor_min_approvals")
    approved_amount = fields.Float(readonly=True, help="Document total when this approval was given.")
    document_name = fields.Char(string="Document", compute="_compute_document_name")

    # ------------------------------------------------------------------ who approves

    @api.model
    def _get_reviewer_fields(self):
        return super()._get_reviewer_fields() + ["extra_reviewer_ids", "approved_by_ids"]

    def _get_reviewers(self):
        users = super()._get_reviewers() or self.env["res.users"]
        if self.review_type == "floor_manager":
            record = self._floor_record()
            if record is not None and hasattr(record, "_floor_maker_employee"):
                users |= record._floor_maker_employee().parent_id.user_id
        users |= self.extra_reviewer_ids
        # somebody who has already given one of several approvals does not approve twice
        return users - self._floor_blocked_users() - self.approved_by_ids

    def _floor_company(self):
        self.ensure_one()
        if self.company_id:
            return self.company_id
        record = self._floor_record()
        if record and "company_id" in record._fields and record.company_id:
            return record.company_id
        return self.env.company

    def _floor_blocked_users(self):
        """Who may not approve: the person who made the document (four-eyes rule).
        The company's final approver is the exception; documents made by the system
        block nobody."""
        self.ensure_one()
        company = self._floor_company().sudo()
        record = self._floor_record()
        if not company.floor_block_self_approval or record is None:
            return self.env["res.users"]
        return record.sudo().create_uid.filtered(lambda u: u != company.floor_approval_owner_id)

    def _floor_askers(self):
        """The people who want to know what happens to the request."""
        self.ensure_one()
        record = self._floor_record()
        creator = record.sudo().create_uid if record is not None else self.env["res.users"]
        return (self.requested_by | creator).filtered(lambda u: u.active and not u._is_superuser())

    def _floor_record(self):
        self.ensure_one()
        if not self.model or self.model not in self.env or not self.res_id:
            return None
        return self.env[self.model].browse(self.res_id).exists() or None

    def _compute_document_name(self):
        for review in self:
            record = review._floor_record()
            review.document_name = record.display_name if record else False

    def action_open_document(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": self.model,
            "res_id": self.res_id,
            "views": [(False, "form")],
            "target": "current",
        }

    # ------------------------------------------------------------------ life cycle

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # created directly as pending (normally they start as "waiting")
        records.filtered(lambda r: r.status == "pending" and not r.pending_since)._floor_on_pending()
        return records

    def write(self, vals):
        status = vals.get("status")
        becoming_pending = self.browse()
        if status == "pending":
            # The standard code opens every waiting level at once when somebody confirms
            # or approves. With levels in order, a level only opens when the ones before
            # it are answered.
            too_early = self.filtered(lambda r: r._floor_too_early())
            if too_early:
                self -= too_early
                if not self:
                    return True
            becoming_pending = self.filtered(lambda r: r.status != "pending")
        if status == "approved":
            # rules that need several approvals: count this one, and stay open until enough
            not_enough = self.browse()
            for review in self.filtered(lambda r: r.status == "pending" and r.approvals_needed > 1):
                if review._floor_count_approval(vals):
                    not_enough |= review
            if not_enough:
                self -= not_enough
                if not self:
                    return True
            for review in self.filtered(lambda r: r.status != "approved"):
                record = review._floor_record()
                amount = record._floor_amount() if record is not None and hasattr(record, "_floor_amount") else None
                if amount is not None:
                    super(TierReview, review).write({"approved_amount": amount})
        answered = self.browse()
        if status in ("approved", "rejected"):
            answered = self.filtered(lambda r: r.status != status)
        res = super().write(vals)
        if becoming_pending:
            becoming_pending._floor_on_pending()
        for review in answered:
            review._floor_post_answer()
        if status and status not in OPEN:
            super().write({"remind_at": False, "escalate_at": False})
            self._floor_sync_activities()
        return res

    def _floor_count_approval(self, vals):
        """Record one of several approvals. True when more are still needed."""
        self.ensure_one()
        user = self.env["res.users"].browse(vals.get("done_by")) or self.env.user
        given = self.approved_by_ids | user
        super(TierReview, self).write({"approved_by_ids": [(4, user.id)]})
        if len(given) >= self.approvals_needed:
            return False
        self._floor_post(
            self.env._(
                "Approved by %(who)s (%(rule)s). %(given)s of %(needed)s approvals given.",
                who=user.name,
                rule=self.name or "",
                given=len(given),
                needed=self.approvals_needed,
            ),
            self._floor_askers(),
        )
        self._floor_sync_activities()
        if not self.reviewer_ids.filtered(lambda u: not u._floor_is_away()):
            self._floor_escalate(self.env._("Not enough people are available to approve this."))
        return True

    def _floor_too_early(self):
        self.ensure_one()
        if self.status != "waiting" or not self.approve_sequence:
            return False
        if self.approve_sequence_bypass and self.env.user in self.reviewer_ids:
            return False  # "same approver as the level before" shortcut
        return bool(
            self.sudo().search_count(
                [
                    ("model", "=", self.model),
                    ("res_id", "=", self.res_id),
                    ("sequence", "<", self.sequence),
                    ("status", "in", OPEN),
                    ("id", "!=", self.id),
                ],
                limit=1,
            )
        )

    def unlink(self):
        documents = [(review.model, review.res_id) for review in self]
        res = super().unlink()
        self._floor_sync_activities_for(documents)
        return res

    def _floor_due(self, start, hours):
        """`hours` after `start`, counting working time when the rule says so."""
        self.ensure_one()
        if not hours or hours <= 0:
            return False
        calendar = self._floor_company().sudo().resource_calendar_id
        if self.definition_id.floor_working_hours_only and calendar:
            due = calendar.plan_hours(hours, pytz.utc.localize(start), compute_leaves=True)
            if due:
                return due.astimezone(pytz.utc).replace(tzinfo=None)
        return start + timedelta(hours=hours)

    def _floor_on_pending(self):
        now = fields.Datetime.now()
        for review in self:
            definition = review.definition_id
            review.write(
                {
                    "pending_since": now,
                    "approved_by_ids": [(5, 0, 0)],
                    "reminder_count": 0,
                    "escalation_level": "none",
                    "escalation_note": False,
                    "remind_at": review._floor_due(now, definition.floor_remind_after_hours),
                    "escalate_at": review._floor_due(now, definition.floor_escalate_after_hours),
                }
            )
            review._floor_route()

    # ------------------------------------------------------------------ routing

    def _floor_route(self):
        """Bring in cover for people who are away; escalate when nobody is left."""
        self.ensure_one()
        notes = []
        for user in self.reviewer_ids:
            if not user._floor_is_away():
                continue
            cover = user._floor_cover()
            if cover and cover not in self.reviewer_ids and self._floor_may_approve(cover):
                self.write({"extra_reviewer_ids": [(4, cover.id)]})
                notes.append(
                    self.env._("%(away)s is away, so %(cover)s can approve instead.", away=user.name, cover=cover.name)
                )
        available = self.reviewer_ids.filtered(lambda u: not u._floor_is_away())
        if notes:
            self._floor_post(" ".join(notes), available)
        if available:
            self._floor_schedule_activity(available)
        else:
            self._floor_escalate(self.env._("Nobody who can approve this is available."))

    def _floor_may_approve(self, user):
        """Can `user` be added as an approver of this review?"""
        self.ensure_one()
        if not user or not user.active:
            return False
        return user not in self._floor_blocked_users()

    def _floor_escalation_candidates(self):
        self.ensure_one()
        company = self._floor_company().sudo()
        return self.definition_id.sudo().floor_escalation_user_id | company.floor_approval_owner_id

    def _floor_escalate(self, reason):
        """Add the next person up. With nobody left, flag the review; never approve by itself."""
        self.ensure_one()
        target = self.env["res.users"]
        for candidate in self._floor_escalation_candidates():
            person = candidate
            if candidate._floor_is_away():
                person = candidate._floor_cover()
            if person and person not in self.reviewer_ids and self._floor_may_approve(person):
                target = person
                break
        now = fields.Datetime.now()
        if not target:
            self._floor_mark_stuck(reason)
            return False
        definition = self.definition_id
        self.write(
            {
                "extra_reviewer_ids": [(4, target.id)],
                "escalation_level": "escalated",
                "escalation_note": reason,
                "remind_at": self._floor_due(now, definition.floor_remind_after_hours),
                "escalate_at": self._floor_due(now, definition.floor_escalate_after_hours),
            }
        )
        self._floor_post(
            self.env._("%(reason)s The approval now also goes to %(name)s.", reason=reason, name=target.name),
            target | self._floor_askers(),
        )
        self._floor_schedule_activity(target)
        return True

    def _floor_mark_stuck(self, reason):
        self.ensure_one()
        company = self._floor_company().sudo()
        self.write(
            {
                "escalation_level": "stuck",
                "escalation_note": reason,
                "escalate_at": False,
                "remind_at": fields.Datetime.now() + timedelta(hours=24),
            }
        )
        self._floor_post(
            self.env._(
                "%(reason)s There is nobody further up to send it to, so it is still waiting. "
                "Nothing has been approved automatically.",
                reason=reason,
            ),
            self.reviewer_ids | self._floor_askers() | company.floor_approval_owner_id,
        )

    # ------------------------------------------------------------------ follow-up (scheduled)

    @api.model
    def _cron_floor_follow_up(self):
        now = fields.Datetime.now()
        due = self.search(
            [("status", "=", "pending"), "|", ("remind_at", "<=", now), ("escalate_at", "<=", now)]
        )
        for review in due:
            try:
                with self.env.cr.savepoint():
                    review._floor_follow_up(now)
            except Exception:  # one broken document must not stop the others
                _logger.exception("Approval follow-up failed for review %s", review.id)
        return True

    def _floor_follow_up(self, now):
        self.ensure_one()
        record = self._floor_record()
        if record is None:
            self.unlink()  # the document is gone
            return
        if hasattr(record, "_check_state_from_condition") and not record._check_state_from_condition():
            # no longer waiting for approval (confirmed or cancelled another way)
            self.write({"remind_at": False, "escalate_at": False})
            return
        if self.escalate_at and self.escalate_at <= now and self.escalation_level != "stuck":
            hours = self.definition_id.floor_escalate_after_hours
            self._floor_escalate(self.env._("No answer in %s hours.", f"{hours:g}"))
            return
        if self.remind_at and self.remind_at <= now:
            self._floor_remind(now)

    def _floor_remind(self, now):
        self.ensure_one()
        waiting_days = (now - (self.pending_since or now)).days
        if waiting_days >= 1:
            body = self.env._("Reminder: this has been waiting for approval for %s day(s).", waiting_days)
        else:
            body = self.env._("Reminder: this is waiting for approval.")
        self._floor_post(body, self.reviewer_ids)
        if self.escalation_level == "stuck":
            next_reminder = now + timedelta(hours=24)
        else:
            next_reminder = self._floor_due(now, self.definition_id.floor_remind_after_hours)
        self.write({"reminder_count": self.reminder_count + 1, "remind_at": next_reminder})

    # ------------------------------------------------------------------ telling people

    def _floor_post(self, body, users):
        """Internal note on the document, sent to `users` only (never to customers or vendors)."""
        self.ensure_one()
        record = self._floor_record()
        if record is None or not hasattr(record, "message_post"):
            return
        partners = users.sudo().filtered("active").partner_id
        record.sudo().message_post(
            body=Markup("<p>%s</p>") % body,
            partner_ids=partners.ids,
            subtype_xmlid="mail.mt_note",
            message_type="notification",
        )

    def _floor_post_answer(self):
        """Every approval and rejection goes into the document's history and to whoever asked."""
        self.ensure_one()
        who = (self.done_by or self.env.user).name
        if self.status == "approved":
            if self.comment:
                body = self.env._(
                    "Approved by %(who)s: %(comment)s (%(rule)s)", who=who, comment=self.comment, rule=self.name or ""
                )
            else:
                body = self.env._("Approved by %(who)s (%(rule)s).", who=who, rule=self.name or "")
        else:
            body = self.env._(
                "Rejected by %(who)s: %(reason)s",
                who=who,
                reason=self.comment or self.env._("no reason given"),
            )
        self._floor_post(body, self._floor_askers())

    def _floor_schedule_activity(self, users):
        self.ensure_one()
        record = self._floor_record()
        if record is None or not hasattr(record, "activity_schedule"):
            return
        existing = record.sudo().activity_ids.filtered(
            lambda a: a.activity_type_id == self.env.ref(ACTIVITY_TYPE, raise_if_not_found=False)
        )
        for user in users - existing.user_id:
            # the approver is told once, by the "waiting for approval" note; no second e-mail
            record.sudo().with_context(mail_activity_quick_update=True).activity_schedule(
                ACTIVITY_TYPE,
                user_id=user.id,
                summary=self.env._("Approve or reject"),
                note=self.env._("%s is waiting for your approval.", record.display_name),
            )

    def _floor_sync_activities(self):
        self._floor_sync_activities_for({(review.model, review.res_id) for review in self})

    @api.model
    def _floor_sync_activities_for(self, documents):
        """Remove approval to-dos of people who have nothing left to approve on a document."""
        activity_type = self.env.ref(ACTIVITY_TYPE, raise_if_not_found=False)
        if not activity_type:
            return
        for model, res_id in set(documents):
            if not model or model not in self.env or not res_id:
                continue
            record = self.env[model].browse(res_id).exists()
            if not record or "activity_ids" not in record._fields:
                continue
            still = self.sudo().search(
                [("model", "=", model), ("res_id", "=", res_id), ("status", "=", "pending")]
            ).reviewer_ids
            record.sudo().activity_ids.filtered(
                lambda a, still=still: a.activity_type_id == activity_type and a.user_id not in still
            ).unlink()
