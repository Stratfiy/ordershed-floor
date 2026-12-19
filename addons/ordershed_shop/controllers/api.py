"""Shop API for ordershed.com and the team's tools.

Every call sends an API key as a Bearer token (Floor: Preferences > Account Security >
New API key, scope "rpc") and runs as that key's user, with that user's access rights.
Bodies and answers are JSON. Answers are {"ok": true, ...} or {"ok": false, "error": "..."}.

    GET  /shop/api/v1/buyer/<id>           terms, credit free, open cart, lines waiting for a price
    POST /shop/api/v1/waiting              add made-to-order lines to a buyer's open cart
    POST /shop/api/v1/waiting/<id>/price   set the price; optionally add it to the cart

The parsed BOM from ordershed.com/upload is posted to /waiting, so the buyer sees
"Price coming" in the cart while the shops price the parts.
"""

import json

from odoo import fields, http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

MAX_LINES = 100


def _reply(payload, status=200):
    headers = [("Content-Type", "application/json"), ("Cache-Control", "no-store")]
    return request.make_response(json.dumps(payload, default=str), headers=headers, status=status)


def _fail(message, status=400):
    return _reply({"ok": False, "error": message}, status)


def _body():
    try:
        data = json.loads(request.httprequest.get_data() or b"{}")
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


class ShopApi(http.Controller):

    def _buyer(self, partner_id=None, email=None):
        Partner = request.env["res.partner"]
        if partner_id:
            partner = Partner.browse(int(partner_id)).exists()
        elif email:
            partner = Partner.search([("email", "=ilike", email.strip())], limit=1)
        else:
            partner = Partner
        return partner

    def _open_cart(self, partner):
        """The buyer's newest draft website order, or a new one."""
        Order = request.env["sale.order"]
        cart = Order.search([("partner_id", "=", partner.id), ("state", "=", "draft"),
                             ("website_id", "!=", False)], order="id desc", limit=1)
        if not cart:
            website = request.env["website"].search([("company_id", "=", request.env.company.id)], limit=1)
            cart = Order.create({"partner_id": partner.id, "website_id": website.id})
        return cart

    def _pending_json(self, pending):
        return {"id": pending.id, "part": pending.name, "quantity": pending.product_qty,
                "reference": pending.reference or None, "state": pending.state,
                "price_each": pending.price_unit or None, "lead_days": pending.lead_days or None,
                "price_promised_by": pending.promised_at, "cart": pending.order_id.name or None}

    @http.route("/shop/api/v1/buyer/<int:partner_id>", type="http", auth="bearer", bearer_scope="rpc",
                methods=["GET"], csrf=False, readonly=True, save_session=False)
    def buyer(self, partner_id):
        try:
            partner = self._buyer(partner_id)
            if not partner:
                return _fail("buyer not found", 404)
            company = partner.commercial_partner_id
            carts = request.env["sale.order"].search(
                [("partner_id", "child_of", company.id), ("state", "=", "draft"), ("website_id", "!=", False)])
            waiting = request.env["os.cart.pending"].search(
                [("partner_id", "child_of", company.id), ("state", "in", ("pending", "priced"))])
            return _reply({
                "ok": True,
                "buyer": {"id": company.id, "name": company.name, "gstin": company.vat or None},
                "pay_in_30_days": {"approved": company.os_terms_approved, "credit_limit": company.credit_limit,
                                   "credit_free": company.os_credit_available,
                                   "currency": request.env.company.currency_id.name},
                "open_carts": [{"order": c.name, "total": c.amount_total} for c in carts],
                "waiting_for_price": [self._pending_json(p) for p in waiting],
            })
        except AccessError:
            return _fail("not allowed for this API key", 403)

    @http.route("/shop/api/v1/waiting", type="http", auth="bearer", bearer_scope="rpc",
                methods=["POST"], csrf=False, save_session=False)
    def add_waiting(self):
        data = _body()
        if data is None:
            return _fail("send a JSON object")
        lines = data.get("lines")
        if not isinstance(lines, list) or not lines or len(lines) > MAX_LINES:
            return _fail("lines: send 1 to %d lines" % MAX_LINES)
        try:
            partner = self._buyer(data.get("partner_id"), data.get("email"))
            if not partner:
                return _fail("buyer not found: send partner_id or the email of a buyer login", 404)
            cart = self._open_cart(partner)
            vals_list = []
            for line in lines:
                if not isinstance(line, dict) or not str(line.get("part") or "").strip():
                    return _fail("each line needs a part name")
                qty = line.get("quantity", 1)
                if isinstance(qty, bool) or not isinstance(qty, (int, float)) or qty <= 0:
                    return _fail("quantity must be a number above zero for '%s'" % line["part"])
                promised = line.get("price_promised_by")
                vals_list.append({
                    "name": str(line["part"]).strip()[:200], "partner_id": partner.id, "order_id": cart.id,
                    "product_qty": qty, "reference": (line.get("reference") or "")[:200] or False,
                    "note": (line.get("details") or "")[:4000] or False,
                    "promised_at": fields.Datetime.to_datetime(promised) if promised else False,
                })
            created = request.env["os.cart.pending"].create(vals_list)
            return _reply({"ok": True, "cart": cart.name, "lines": [self._pending_json(p) for p in created]})
        except AccessError:
            return _fail("not allowed for this API key", 403)
        except (ValueError, ValidationError, UserError) as exc:
            return _fail(str(exc))

    @http.route("/shop/api/v1/waiting/<int:pending_id>/price", type="http", auth="bearer", bearer_scope="rpc",
                methods=["POST"], csrf=False, save_session=False)
    def set_price(self, pending_id):
        data = _body()
        if data is None:
            return _fail("send a JSON object")
        price = data.get("price_each")
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
            return _fail("price_each must be a number above zero")
        try:
            pending = request.env["os.cart.pending"].browse(pending_id).exists()
            if not pending:
                return _fail("line not found", 404)
            if pending.state not in ("pending", "priced"):
                return _fail("this line is already %s" % pending.state)
            vals = {"price_unit": price}
            if isinstance(data.get("lead_days"), int) and data["lead_days"] > 0:
                vals["lead_days"] = data["lead_days"]
            pending.write(vals)
            if data.get("add_to_cart"):
                pending.action_add_to_cart()
            return _reply({"ok": True, "line": self._pending_json(pending)})
        except AccessError:
            return _fail("not allowed for this API key", 403)
        except (ValueError, ValidationError, UserError) as exc:
            return _fail(str(exc))
