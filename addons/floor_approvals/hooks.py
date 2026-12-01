# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).


def post_init_hook(env):
    """Give every company a final approver, so an approval can always end somewhere."""
    admin = env.ref("base.user_admin", raise_if_not_found=False)
    if admin:
        env["res.company"].search([("floor_approval_owner_id", "=", False)]).write(
            {"floor_approval_owner_id": admin.id}
        )
    for definition in env["tier.definition"].with_context(active_test=False).search([]):
        definition.floor_order = 10000 - definition.sequence
