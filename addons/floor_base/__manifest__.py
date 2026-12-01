# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "OrderShed Floor",
    "summary": "OrderShed Floor branding: name, colours, login, no third-party upsells",
    "version": "20.0.1.0.0",
    "category": "Hidden",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["web", "base_setup", "mail"],
    "data": [
        "views/branding_templates.xml",
        "data/branding_data.xml",
    ],
    "assets": {
        "web._assets_primary_variables": [
            ("prepend", "floor_base/static/src/scss/primary_variables.scss"),
        ],
        "web.assets_frontend": [
            "floor_base/static/src/scss/frontend.scss",
        ],
        "web.assets_backend": [
            "floor_base/static/src/js/floor_branding.esm.js",
        ],
    },
    "auto_install": False,
    "installable": True,
}
