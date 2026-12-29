# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed supplier app",
    "summary": "The supplier's side as one app: sign up with an email code, get verified step by step, choose processes or a catalogue, "
               "keep stock, accept orders, send updates and test certificates, create shipments with labels, and see every payout",
    "version": "20.0.1.0.0",
    "category": "Hidden",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_app", "ordershed_seller", "ordershed_payouts"],
    "data": [
        "security/ir.access.csv",
        "data/data.xml",
        "report/shipment.xml",
        "views/floor_views.xml",
        "views/shell.xml",
        "views/join.xml",
        "views/verify.xml",
        "views/orders.xml",
        "views/stock.xml",
    ],
    "assets": {"web.assets_frontend": ["ordershed_vendor/static/src/vendor.scss", "ordershed_vendor/static/src/vendor.js"]},
    "installable": True,
}
