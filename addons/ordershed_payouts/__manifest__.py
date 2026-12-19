{
    "name": "OrderShed Payouts",
    "summary": "Pay shops on time: MSME 45-day deadlines, three-way match and GSTR-2B checks, 30% PO advances to shops, weekly payout batches with a bank upload file and payment advice; payment reminders to buyers",
    "version": "20.0.1.0.0",
    "category": "Accounting",
    "author": "NAutomation Labs Private Limited",
    "license": "AGPL-3",
    "depends": ["account", "purchase_stock", "portal", "l10n_in", "floor_gst"],
    "data": [
        "security/ir.access.csv",
        "data/mail_templates.xml",
        "data/cron.xml",
        "views/payout_views.xml",
        "views/account_move_views.xml",
        "views/portal_templates.xml",
    ],
    "installable": True,
}
