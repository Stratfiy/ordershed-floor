# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Decibyl for buying",
    "summary": "Decibyl does the purchase work in Floor, from request to paid bill: request, ask vendors, compare, order, "
               "approve, receive, bill with three-way match, payment record. A person confirms each step",
    "version": "20.0.1.0.0",
    "category": "Purchases",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["floor_akbar", "purchase_stock"],
    "data": [
        "security/ir.access.csv",
        "data/data.xml",
        "views/floor_need_views.xml",
    ],
    "auto_install": True,
    "installable": True,
}
