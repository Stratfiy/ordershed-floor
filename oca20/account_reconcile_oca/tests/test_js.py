# Copyright 2025 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import odoo
from odoo.tools import mute_logger

from odoo.addons.web.tests.test_js import WebSuite


@odoo.tests.tagged("post_install", "-at_install")
class TestAccountReconcileOCAJS(WebSuite):
    """Test Account Reconcile OCA JS code"""

    @mute_logger(
        "odoo.addons.account_reconcile_oca.tests.test_js.TestAccountReconcileOCAJS.test_automation_oca"
    )
    def test_automation_oca(self, modules=None):
        # Odoo 20: Hoot suites are cross-module and filter by module list
        self.test_unit_desktop(["account_reconcile_oca"])
