# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "OrderShed buyer app",
    "summary": "The buyer's screens as one app: a menu, a home page with what needs them, and one compact style on every page",
    "version": "20.0.1.0.0",
    "category": "Hidden",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["ordershed_agents", "ordershed_deals", "ordershed_web_theme"],
    "data": ["views/shell.xml", "views/home.xml"],
    "assets": {"web.assets_frontend": ["ordershed_app/static/src/app.scss", "ordershed_app/static/src/app.js"]},
    "auto_install": True,
    "installable": True,
}
