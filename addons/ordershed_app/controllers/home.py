# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import http
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal


class Home(CustomerPortal):

    @http.route()
    def home(self, **kw):
        app = request.env.user._os_app()
        if not app:
            return super().home(**kw)
        return request.render("ordershed_app.home", {"home": app["company"]._os_home(), "app": app, "page_name": "home"})
