# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class TierValidation(models.AbstractModel):
    _inherit = "tier.validation"

    floor_status_note = fields.Char(compute="_compute_floor_status_note")

    @api.depends("review_ids.status", "review_ids.reviewer_ids", "review_ids.escalation_level", "review_ids.approved_by_ids")
    def _compute_floor_status_note(self):
        """One line for the banner: who it is waiting for, or who rejected it and why."""
        for rec in self:
            note = False
            rejected = rec.review_ids.filtered(lambda r: r.status == "rejected")[:1]
            pending = rec.review_ids.filtered(lambda r: r.status == "pending").sorted("sequence")[:1]
            if rejected:
                note = self.env._(
                    "%(who)s: %(why)s",
                    who=rejected.done_by.name or self.env._("Approver"),
                    why=rejected.comment or self.env._("no reason given"),
                )
            elif pending:
                names = ", ".join(pending.reviewer_ids.mapped("name")) or self.env._("nobody yet")
                note = self.env._("Waiting for %(names)s. Rule: %(rule)s.", names=names, rule=pending.name or "")
                if pending.approvals_needed > 1:
                    note = self.env._(
                        "%(note)s %(given)s of %(needed)s approvals given.",
                        note=note,
                        given=len(pending.approved_by_ids),
                        needed=pending.approvals_needed,
                    )
                if pending.escalation_level != "none" and pending.escalation_note:
                    note = f"{note} {pending.escalation_note}"
            rec.floor_status_note = note

    # ------------------------------------------------------------------ rules by amount

    def _floor_amount(self):
        """Document total in the company currency, or None when the document has no total."""
        self.ensure_one()
        if "amount_total" not in self._fields:
            return None
        amount = self.amount_total
        company = self._get_company()
        currency = self.currency_id if "currency_id" in self._fields else company.currency_id
        if currency and company and currency != company.currency_id:
            amount = currency._convert(amount, company.currency_id, company, fields.Date.context_today(self))
        return amount

    def evaluate_tier(self, tier):
        records = super().evaluate_tier(tier)
        if records and tier.floor_min_amount:
            precision = (tier.company_id or self.env.company).currency_id.rounding
            records = records.filtered(
                lambda r: r._floor_amount() is not None
                and float_compare(r._floor_amount(), tier.floor_min_amount, precision_rounding=precision) >= 0
            )
        tier = tier.sudo()
        if records and tier.floor_partner_ids and "partner_id" in self._fields:
            partners = tier.floor_partner_ids
            records = records.filtered(
                lambda r: r.partner_id in partners or r.partner_id.commercial_partner_id in partners
            )
        if records and tier.floor_product_categ_ids:
            categories = self.env["product.category"].sudo().search(
                [("id", "child_of", tier.floor_product_categ_ids.ids)]
            )
            records = records.filtered(lambda r: r._floor_item_categories() & categories)
        if records and tier.floor_department_ids:
            departments = tier.floor_department_ids
            records = records.filtered(lambda r: r._floor_maker_employee().department_id in departments)
        return records

    def _floor_item_categories(self):
        """Categories of the items on the document (through its lines, or its own item)."""
        self.ensure_one()
        record = self.sudo()
        if "order_line" in self._fields and "product_id" in record.order_line._fields:
            return record.order_line.product_id.categ_id
        if "product_id" in self._fields:
            return record.product_id.categ_id
        return self.env["product.category"]

    def _floor_maker_employee(self):
        """Employee record of the person who made the document, in the document's company."""
        self.ensure_one()
        maker = self.sudo().create_uid
        company = self._get_company()
        employees = maker.employee_ids
        return (employees.filtered(lambda e: e.company_id == company) or employees)[:1]

    # ------------------------------------------------------------------ changes while or after approval

    def _floor_material_fields(self):
        """Fields whose change makes an approval stale. None = this model keeps the
        strict standard behaviour (no edits at all while an approval is open)."""
        return None

    def _floor_skip(self):
        return self.env.context.get("skip_validation_check")

    def _floor_reset_approval(self):
        """The document changed, so what was approved (or rejected, or being looked at) is void."""
        self.ensure_one()
        if not self.review_ids:
            return
        self.restart_validation()
        if hasattr(self, "message_post"):
            self.sudo().message_post(
                body=self.env._(
                    "The approval was reset because the document was changed. Send it for approval again."
                ),
                subtype_xmlid="mail.mt_note",
                message_type="notification",
            )

    def _tier_validation_check_state_on_write(self, vals):
        """Same checks as the standard module, with an error message a buyer can act on."""
        if self._floor_material_fields() is None:
            return super()._tier_validation_check_state_on_write(vals)
        already_sent = {rec.id for rec in self if rec.review_ids}
        try:
            return super()._tier_validation_check_state_on_write(vals)
        except ValidationError as error:
            for rec in self:
                if not rec._check_state_conditions(vals):
                    continue
                if rec.id not in already_sent:
                    rules = ", ".join(rec._floor_applicable_definitions().mapped("name"))
                    raise ValidationError(
                        self.env._(
                            "%(doc)s needs approval before this step.\n%(rules)s\n\n"
                            "Press “Send for approval”.",
                            doc=rec.display_name,
                            rules=rules,
                        )
                    ) from error
                if rec.validation_status == "rejected":
                    raise ValidationError(
                        self.env._(
                            "%(doc)s was rejected by %(note)s\n\nChange it and send it for approval again.",
                            doc=rec.display_name,
                            note=rec.floor_status_note or "",
                        )
                    ) from error
                if rec.validation_status != "validated":
                    raise ValidationError(
                        self.env._(
                            "%(doc)s is still waiting for approval.\n%(note)s",
                            doc=rec.display_name,
                            note=rec.floor_status_note or "",
                        )
                    ) from error
            raise

    def _tier_validation_check_write_allowed(self, vals):
        material = self._floor_material_fields()
        if material is None or self._floor_skip():
            return super()._tier_validation_check_write_allowed(vals)
        strict = self.browse()
        for rec in self:
            in_approval = rec.review_ids and rec._check_tier_state_transition(vals)
            if not in_approval or rec._check_allow_write_under_validation(vals):
                strict |= rec
            elif material & set(vals):
                rec._floor_reset_approval()
            # anything else (notes, dates, "sent" status) does not touch what was approved
        return super(TierValidation, strict)._tier_validation_check_write_allowed(vals)

    def _floor_before_line_change(self):
        """Called by order lines before they change."""
        for rec in self:
            if rec._floor_skip() or not rec.review_ids:
                continue
            if rec[rec._state_field] in rec._state_from and self.env.user not in rec._floor_writing_reviewers():
                rec._floor_reset_approval()

    def _floor_writing_reviewers(self):
        self.ensure_one()
        if all(self.review_ids.mapped("definition_id.allow_write_for_reviewer")):
            return self.reviewer_ids
        return self.env["res.users"]

    def _floor_scope_snapshot(self):
        """What applies to confirmed documents before a change: {id: (rule ids, amount)}."""
        snapshot = {}
        for rec in self:
            if rec._floor_skip() or rec[rec._state_field] not in rec._state_to:
                continue
            snapshot[rec.id] = (set(rec._floor_applicable_definitions().ids), rec._floor_amount())
        return snapshot

    def _floor_applicable_definitions(self):
        self.ensure_one()
        definitions = self.env["tier.definition"].sudo().search(
            [("model", "=", self._name), ("company_id", "in", [False] + self._get_company().ids)]
        )
        return definitions.filtered(lambda d: self.evaluate_tier(d))

    def _floor_check_scope(self, snapshot):
        """After a change to a confirmed document: it must still be inside what was approved."""
        for rec in self:
            if rec.id not in snapshot or rec[rec._state_field] not in rec._state_to:
                continue
            before_rules, before_amount = snapshot[rec.id]
            approved = rec.review_ids.filtered(lambda r: r.status == "approved")
            new_rules = rec._floor_applicable_definitions().filtered(
                lambda d: d.id not in before_rules and d not in approved.definition_id
            )
            if new_rules:
                raise ValidationError(
                    self.env._(
                        "%(doc)s is already confirmed, and this change needs an approval it does not have "
                        "(%(rules)s). Cancel it, set it back to draft, change it and send it for approval.",
                        doc=rec.display_name,
                        rules=", ".join(new_rules.mapped("name")),
                    )
                )
            amount = rec._floor_amount()
            approved_amounts = [a for a in approved.mapped("approved_amount") if a]
            if amount is None or not approved_amounts or before_amount is None or amount <= before_amount:
                continue
            tolerance = rec._get_company().sudo().floor_approval_tolerance or 0.0
            limit = max(approved_amounts) * (1 + tolerance / 100.0)
            currency = rec._get_company().currency_id
            if float_compare(amount, limit, precision_rounding=currency.rounding) > 0:
                raise ValidationError(
                    self.env._(
                        "%(doc)s was approved for %(approved)s. This change takes it to %(new)s, which is more "
                        "than the %(tolerance)s%% allowed after approval. Cancel it, set it back to draft, "
                        "change it and send it for approval again.",
                        doc=rec.display_name,
                        approved=currency.format(max(approved_amounts)),
                        new=currency.format(amount),
                        tolerance=f"{tolerance:g}",
                    )
                )

    def write(self, vals):
        material = self._floor_material_fields()
        snapshot = {}
        if material and material & set(vals):
            snapshot = self._floor_scope_snapshot()
        res = super().write(vals)
        if snapshot:
            self._floor_check_scope(snapshot)
        return res

    # ------------------------------------------------------------------ plain words in the history

    def _notify_created_review_body(self):
        return self.env._("Sent for approval by %s.", self.env.user.name)

    def _notify_requested_review_body(self):
        pending = self.review_ids.filtered(lambda r: r.status == "pending").sorted("sequence")[:1]
        names = ", ".join(pending.reviewer_ids.mapped("name"))
        if not names:
            return self.env._("Waiting for approval.")
        return self.env._(
            "Waiting for approval from %(names)s. Rule: %(rule)s.", names=names, rule=pending.name or ""
        )

    def _notify_accepted_reviews(self):
        """Replaced by the note every answer leaves (tier.review._floor_post_answer). The
        standard message is skipped for the last approval of a document, which is the one
        people most want to see."""
        return

    def _notify_rejected_review(self):
        return

    def _notify_restarted_review_body(self):
        return self.env._("Approval started again by %s.", self.env.user.name)

    # ------------------------------------------------------------------ rejecting needs a reason

    def _floor_reject_reason_required(self):
        self.ensure_one()
        return self._get_company().sudo().floor_reject_reason_required

    def reject_tier(self):
        self.ensure_one()
        if self._floor_reject_reason_required() and not self.has_comment:
            sequences = self._get_sequences_to_approve(self.env.user)
            reviews = self.review_ids.filtered(lambda x: x.sequence in sequences)
            return self._add_comment("reject", reviews)
        return super().reject_tier()

    def _rejected_tier(self, tiers=False):
        self.ensure_one()
        if self._floor_reject_reason_required():
            mine = (tiers or self.review_ids).filtered(
                lambda r: r.status == "pending" and self.env.user in r.reviewer_ids
            )
            if any(not (review.comment or "").strip() for review in mine):
                raise UserError(self.env._("Say why you are rejecting it, so it can be put right."))
        return super()._rejected_tier(tiers)
