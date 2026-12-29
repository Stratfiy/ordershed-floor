# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed control",
    "summary": "One page to run OrderShed from Floor: what buyers, suppliers and our team are waiting for, and every on/off switch",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_vendor", "ordershed_crew"],
    "data": ["security/ir.access.csv", "views/control.xml"],
    "assets": {"web.assets_backend": ["ordershed_control/static/src/control.scss"]},
    "installable": True,
}
