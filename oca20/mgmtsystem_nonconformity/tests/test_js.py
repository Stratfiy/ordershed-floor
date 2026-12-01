# Copyright 2025 Dixmit
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import odoo

from odoo.addons.web.tests.test_js import HootCommon, unit_test_error_checker


@odoo.tests.tagged("post_install", "-at_install")
class TestNonConformityFrontend(HootCommon):
    """Test Non Conformity OCA Frontend"""

    @odoo.tests.no_retry
    def test_non_conformity(self):
        # Odoo 20: build the Hoot filter from the module list
        self._test_params = []
        filters = self._get_hoot_filters(
            self._get_addons_from_asset_bundle("web.assets_unit_tests"),
            ["mgmtsystem_nonconformity"],
        )
        if not filters:
            return
        self.browser_js(
            f"/web/tests?headless&loglevel=2&preset=desktop&timeout=15000{filters}",
            "",
            "",
            login="admin",
            timeout=3600,
            success_signal="[HOOT] Test suite succeeded",
            error_checker=unit_test_error_checker,
        )
