# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed Agents",
    "summary": "Keeps a buyer's stock list, drafts the reorder when an item runs low, finds parts requests in the buyer's own "
               "Outlook, and asks for approval by email, Slack, Teams or Google Chat. A person approves everything.",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_akbar"],
    "external_dependencies": {"python": ["openpyxl", "qrcode", "requests"]},
    "data": [
        "security/ir.access.csv",
        "data/cron.xml",
        "views/agents_views.xml",
        "views/portal_templates.xml",
    ],
    "installable": True,
}
