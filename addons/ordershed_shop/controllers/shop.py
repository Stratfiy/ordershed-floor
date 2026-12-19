from odoo import http
from odoo.exceptions import UserError
from odoo.http import request


class OrderShedCartApproval(http.Controller):

    @http.route("/shop/cart/approval", type="http", auth="public", methods=["POST"], website=True)
    def os_send_cart_for_approval(self, manager_email=None, note=None, **kw):
        order_sudo = request.cart
        if not order_sudo:
            return request.redirect("/shop/cart")
        try:
            order_sudo._os_send_for_approval(manager_email, note or "")
        except UserError:
            return request.redirect("/shop/cart?approval=error")
        return request.redirect("/shop/cart?approval=sent")
