# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Floor Shop Floor",
    "summary": "Certificate and calibration register, lots on hold, operators per machine, absence cover and an operator screen",
    "version": "20.0.1.1.0",
    "category": "Manufacturing",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["mail", "mrp", "stock", "maintenance", "hr_holidays"],
    "data": [
        "security/ir.access.csv",
        "views/certificate_views.xml",
        "views/stock_lot_views.xml",
        "views/workcenter_views.xml",
        "views/operator_views.xml",
        "data/cron.xml",
    ],
    "installable": True,
}
