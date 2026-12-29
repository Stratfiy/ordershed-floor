# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""App names and order in factory language.

Applied when the menu is loaded, so it works whichever apps a factory has
and in whatever order they were installed.
"""

from odoo import api, models

# xmlid of the top-level menu -> (position, name or None to keep the app's own name)
APPS = {
    "floor_base.menu_floor_today": (0, None),
    "ordershed_control.menu_control": (0.2, None),
    "floor_approvals.menu_root": (0.5, None),
    "ordershed_connector.menu_root": (1, "OrderShed jobs"),
    "floor_akbar.menu_root": (0.7, None),
    "ordershed_vendor.menu_root": (3.5, "Suppliers"),
    "crm.crm_menu_root": (2, "Enquiries"),
    "sale.sale_menu_root": (3, "Sales"),
    "purchase.menu_purchase_root": (4, "Purchase"),
    "mrp.menu_mrp_root": (5, "Production"),
    "stock.menu_stock_root": (6, "Stock"),
    "quality_control_oca.qc_menu": (7, "Inspection"),
    "mgmtsystem.menu_mgmtsystem_root": (8, "Quality issues"),
    "maintenance.menu_maintenance_title": (9, "Machines"),
    "account.menu_finance": (10, "Invoices"),
    "hr.menu_hr_root": (11, "People"),
    "hr_attendance.menu_hr_attendance_root": (12, "Attendance"),
    "hr_holidays.menu_hr_holidays_root": (13, "Leave"),
    "helpdesk_mgmt.helpdesk_ticket_main_menu": (14, "Customer support"),
    "contacts.menu_contacts": (15, None),
    "mail.menu_root_discuss": (16, "Messages"),
    "calendar.mail_menu_calendar": (17, None),
    "document_knowledge.menu_document_root": (18, "Documents"),
    "spreadsheet_dashboard.spreadsheet_dashboard_menu_root": (19, "Reports"),
}
# technical apps a factory never needs on its home list
HIDDEN = {"base.menu_tests", "utm.menu_link_tracker_root"}


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def load_menus(self, debug):
        cached = super().load_menus(debug)
        menus = {key: dict(value) for key, value in cached.items()}
        roots = []
        for position, menu_id in enumerate(cached["root"]["children"]):
            menu = menus[menu_id]
            xmlid = menu.get("xmlid")
            if xmlid in HIDDEN and not debug:
                continue
            rank, name = APPS.get(xmlid, (100 + position, None))
            if name:
                menu["name"] = self.env._(name)  # pylint: disable=gettext-variable
            roots.append((rank, position, menu_id))
        menus["root"] = {**cached["root"], "children": [m for _r, _p, m in sorted(roots)]}
        return menus
