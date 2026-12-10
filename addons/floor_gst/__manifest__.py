# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Floor GST Returns",
    "summary": "GST return periods: GSTR-1 built from posted invoices, the file for the GST portal, a GSTR-3B summary and GSTR-2B matching",
    "version": "20.0.1.1.0",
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
