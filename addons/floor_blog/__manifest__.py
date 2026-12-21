# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Floor Blog",
    "summary": "Write blog posts in Floor and publish them to the public website",
    "version": "20.0.1.0.0",
    "category": "Marketing",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "AGPL-3",
    "depends": ["mail", "floor_base", "html_editor"],
    "data": [
        "security/security.xml",
        "security/ir.access.csv",
        "views/blog_views.xml",
        "data/first_posts.xml",
    ],
    "application": True,
    "installable": True,
}
