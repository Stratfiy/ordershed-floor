# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Floor Automations",
    "summary": "Daily owner summary, sales, purchase and shop-floor follow-ups, payment and vendor reminders",
    "version": "20.0.1.1.0",
    "category": "Productivity",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": ["mail", "account", "sale_management", "purchase"],
    "data": ["data/mail_templates.xml", "data/cron.xml"],
    "installable": True,
}
