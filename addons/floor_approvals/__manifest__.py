# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Floor Approvals",
    "summary": "Approval rules by amount, reminders, escalation, cover for people on leave",
    "version": "20.0.1.1.0",
    "category": "Productivity",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["base_tier_validation", "purchase_tier_validation", "sale_tier_validation", "resource", "hr"],
    "data": [
        "data/approval_data.xml",
        "views/approval_views.xml",
        "views/wording.xml",
        "views/menus.xml",
    ],
    "assets": {"web.assets_backend": ["floor_approvals/static/src/**/*"]},
    "post_init_hook": "post_init_hook",
    "application": True,
    "installable": True,
}
