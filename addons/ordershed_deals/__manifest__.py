# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed Deals",
    "summary": "Buyers compare offers side by side with the best fit marked, pay before work starts, and shops are paid by "
               "themselves at each proven milestone: order, inspection passed, buyer accepted",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_akbar", "ordershed_payouts"],
    "external_dependencies": {"python": ["requests"]},
    "data": ["security/ir.access.csv", "data/cron.xml", "views/deals_views.xml", "views/portal_templates.xml"],
    "installable": True,
}
