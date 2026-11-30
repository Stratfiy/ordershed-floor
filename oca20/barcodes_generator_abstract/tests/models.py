# Copyright 2021 Tecnativa - Carlos Roca
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models

# pylint: disable=consider-merging-classes-inherited


class BarcodeRuleUserFake(models.Model):
    _inherit = "barcode.rule"

    generate_model = fields.Selection(
        selection_add=[("res.users.tester", "Users")],
        ondelete={"res.users.tester": "cascade"},
    )

    type = fields.Selection(
        selection_add=[("user", "User")], ondelete={"user": "cascade"}
    )


class BarcodeGeneratorUserFake(models.Model):
    # Odoo 20 port: a standalone test model. Inheriting res.users copied every
    # many2many of res.users (e.g. helpdesk_team_ids) onto the same relation
    # tables, which breaks the registry when such modules are installed.
    _name = "res.users.tester"
    _description = "Res Users Tester"
    _inherit = ["barcode.generate.mixin"]

    name = fields.Char()
    login = fields.Char()
    barcode = fields.Char(copy=False)
