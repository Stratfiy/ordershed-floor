# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Floor Social",
    "summary": "Write, schedule and publish posts to LinkedIn profiles and company pages",
    "version": "20.0.1.0.0",
    "category": "Marketing",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["mail", "floor_base"],
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "security/security.xml",
        "security/ir.access.csv",
        "data/cron.xml",
        "wizard/linkedin_setup_views.xml",
        "views/social_views.xml",
        "views/menus.xml",
    ],
    "application": True,
    "installable": True,
}
