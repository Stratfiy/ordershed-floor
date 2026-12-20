# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "OrderShed web look",
    "summary": "OrderShed header, footer and page style for the buyer and supplier pages",
    "version": "20.0.1.0.0",
    "category": "Hidden",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["website", "portal", "floor_base"],
    "data": ["views/layout.xml"],
    "assets": {
        "web.assets_frontend": [
            "ordershed_web_theme/static/src/scss/pages.scss",
        ],
    },
    "auto_install": True,
    "installable": True,
}
