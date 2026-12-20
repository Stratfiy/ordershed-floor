{
    "name": "OrderShed Sellers",
    "summary": "Shops list their own catalogue on the portal (one by one or by CSV), keep stock and prices current; "
               "we review, publish with our markup, and buyer orders become purchase orders to the shop",
    "version": "20.0.1.0.0",
    "category": "Website/eCommerce",
    "author": "NAutomation Labs Private Limited",
    "license": "AGPL-3",
    "depends": ["ordershed_shop", "purchase", "portal", "l10n_in"],
    "data": [
        "security/ir.access.csv",
        "views/listing_views.xml",
        "views/portal_templates.xml",
    ],
    "installable": True,
}
