# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed agents at work",
    "summary": "Decibyl reads requests, asks shops for prices, chases orders and follows up buyers. Each step waits for a person's yes",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_vendor", "ordershed_agents", "ordershed_docs"],
    "data": ["security/ir.access.csv", "data/cron.xml", "views/work.xml"],
    "installable": True,
}
