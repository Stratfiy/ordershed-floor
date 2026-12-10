# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Floor GST Returns",
    "summary": "GST return periods: GSTR-1 built from posted invoices, with the file for the GST portal and a GSTR-3B summary",
    "version": "20.0.1.0.0",
    "category": "Accounting",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["l10n_in"],
    "data": [
        "security/ir.access.csv",
        "views/gst_return_views.xml",
    ],
    "installable": True,
}
