# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Osprey",
    "summary": "The drone assistant on every Floor screen: answers from Floor's own records, prepares work for a "
               "person to confirm, and keeps every chat for review",
    "version": "20.0.1.0.0",
    "category": "Productivity",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["mail", "floor_base", "floor_mcp"],
    "external_dependencies": {"python": ["boto3"]},
    "data": [
        "security/security.xml",
        "security/ir.access.csv",
        "data/settings.xml",
        "data/cron.xml",
        "data/answers.xml",
        "views/akbar_views.xml",
    ],
    "assets": {
        "web.assets_backend": ["floor_akbar/static/src/akbar.js"],
        "web.assets_frontend": ["floor_akbar/static/src/akbar.js"],
    },
    "application": True,
    "installable": True,
}
