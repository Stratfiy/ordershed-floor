# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "OrderShed Floor",
    "summary": "OrderShed Floor branding: name, colours, login, no third-party upsells",
    "version": "20.0.1.5.0",
    "category": "Hidden",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["web", "base_setup", "mail", "mail_bot", "iap", "digest", "auth_oauth"],
    "data": [
        "views/branding_templates.xml",
        "data/branding_data.xml",
        "data/signup_data.xml",
        "views/today_menu.xml",
    ],
    "assets": {
        "web._assets_primary_variables": [
            ("prepend", "floor_base/static/src/scss/primary_variables.scss"),
        ],
        "web.report_assets_common": [
            "floor_base/static/src/scss/floor_fonts.scss",
            "floor_base/static/src/scss/report.scss",
        ],
        "web.assets_frontend": [
            "floor_base/static/src/scss/floor_fonts.scss",
            "floor_base/static/src/scss/frontend.scss",
        ],
        "web.assets_backend": [
            "floor_base/static/src/scss/floor_fonts.scss",
            "floor_base/static/src/scss/floor_theme.scss",
            "floor_base/static/src/js/floor_branding.esm.js",
            "floor_base/static/src/xml/floor_branding.xml",
            "floor_base/static/src/today/floor_today.esm.js",
            "floor_base/static/src/today/floor_today.xml",
            "floor_base/static/src/today/floor_today.scss",
            "floor_base/static/src/home/floor_home.esm.js",
            "floor_base/static/src/home/floor_app_icon.esm.js",
            "floor_base/static/src/home/floor_home.xml",
            "floor_base/static/src/home/floor_home.scss",
            "floor_base/static/src/scss/floor_brand.scss",
        ],
    },
    "auto_install": False,
    "installable": True,
}
