# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed",
    "summary": "OrderShed jobs in Floor: offers, production, inspection, dispatch, payment",
    "version": "20.0.1.0.0",
    "category": "Manufacturing",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["sale_management", "mrp", "stock", "account", "quality_control_oca"],
    "data": [
        "security/ir.access.csv",
        "data/ordershed_data.xml",
        "views/job_offer_views.xml",
        "views/menus.xml",
    ],
    "application": True,
    "installable": True,
}
