# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Decibyl for OrderShed",
    "summary": "Decibyl for buyers and suppliers: enquiry to order closed in 12 fixed steps read from Floor's own records, "
               "with tracking, documents, supplier quotes, shop updates and rough estimates from our own rate card",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["floor_akbar", "ordershed_docs", "ordershed_shop"],
    "data": [
        "security/ir.access.csv",
        "data/answers.xml",
        "data/cron.xml",
        "views/ordershed_akbar_views.xml",
    ],
    "installable": True,
}
