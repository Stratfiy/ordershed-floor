{
    "name": "OrderShed Suppliers",
    "summary": "Suppliers sign up and get in at once, Amazon Business style: distributors list their catalogue, "
               "manufacturers see jobs and quote their own price, and can switch on the full Floor for their shop. "
               "We compare quotes, add our markup and award the job as a purchase order. Trust grows from New to Verified to Trusted.",
    "version": "20.0.1.1.0",
    "category": "Purchase",
    "author": "NAutomation Labs Private Limited",
    "license": "AGPL-3",
    "depends": ["ordershed_seller", "purchase", "portal", "auth_signup", "crm", "website"],
    "data": [
        "security/ir.access.csv",
        "data/supplier_data.xml",
        "views/supplier_job_views.xml",
        "views/res_partner_views.xml",
        "views/portal_templates.xml",
    ],
    "installable": True,
}
