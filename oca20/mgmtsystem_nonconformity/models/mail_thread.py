# Copyright (C) 2010 Savoir-faire Linux (<http://www.savoirfairelinux.com>).
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import models

from odoo.addons.mail.tools.discuss import Store


class MailThread(models.AbstractModel):
    _inherit = "mail.thread"

    def _get_non_conformities_domain(self):
        return [("res_model", "=", self._name), ("res_id", "=", self.id)]

    def _get_non_conformities_context(self):
        return {}

    def action_view_non_conformities(self):
        self.ensure_one()
        action = self.env.ref(
            "mgmtsystem_nonconformity.open_mgmtsystem_nonconformity_list"
        ).read()[0]
        action["domain"] = self._get_non_conformities_domain()
        action["context"] = self._get_non_conformities_context()
        return action

    # Odoo 20: _thread_to_store was replaced by _store_thread_fields
    def _store_thread_fields(self, res: Store.FieldList, *, request_list, **kwargs):
        result = super()._store_thread_fields(
            res, request_list=request_list, **kwargs
        )
        if request_list:
            can_see = self.env.user.has_group("mgmtsystem.group_mgmtsystem_viewer")
            NonConformity = self.env["mgmtsystem.nonconformity"]

            def count(thread):
                if not can_see:
                    return 0
                return NonConformity.search_count(
                    [("res_model", "=", thread._name), ("res_id", "=", thread.id)]
                )

            res.attr("non_conformity_count", count)
        return result
