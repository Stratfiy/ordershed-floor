# Copyright 2025 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import odoo

from odoo.addons.web.tests.test_js import WebSuite


@odoo.tests.tagged("post_install", "-at_install")
class TestHelpdesMgmtJs(WebSuite):
    """Test Automation OCA"""

    def test_helpdesk_mgmt(self, modules=None):
        # Odoo 20: Hoot suites are cross-module and filter by module list
        self.test_unit_desktop(["helpdesk_mgmt"])
