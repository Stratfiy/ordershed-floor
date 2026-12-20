{
    "name": "OrderShed Shop",
    "summary": "Amazon-style buying for business buyers: pay on 30-day terms, PO number at checkout, send the cart to a manager for approval, made-to-order lines waiting for a price",
    "version": "20.0.1.0.0",
    "category": "Website/eCommerce",
    "author": "NAutomation Labs Private Limited",
    "license": "AGPL-3",
    "depends": ["website_sale", "crm", "payment_custom", "account_payment_custom", "sale_stock", "l10n_in", "floor_mcp"],
    "data": [
        "security/ir.access.csv",
        "data/product_data.xml",
        "data/website_data.xml",
        "views/res_partner_views.xml",
        "views/os_cart_pending_views.xml",
        "views/templates.xml",
        "views/buyer_templates.xml",
    ],
    "installable": True,
}
