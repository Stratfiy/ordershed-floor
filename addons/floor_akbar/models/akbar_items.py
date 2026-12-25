# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Reading "10 x EN8 rod 25 mm @ 120" the same way every time, and finding the record a name means.

Nothing is guessed: a name that fits two records comes back as a question, with the names to choose from.
Also the two sales forms for the team: a new enquiry and a draft quotation.
"""
import re

from odoo import api, models
from odoo.exceptions import UserError

from .akbar_answer import words
from .akbar_brain import plain_number

LINE = re.compile(
    r"^\s*(?:[-*•]\s*)?(?P<qty>\d[\d,]*(?:\.\d+)?)\s*(?:(?P<x>x|×|\*|nos?\.?|pcs?\.?)\s+)?(?P<name>.+?)"
    r"(?:\s*(?:@|=)\s*(?:rs\.?|inr|₹)?\s*(?P<price>\d[\d,]*(?:\.\d+)?)\s*(?:each|/-)?)?\s*$", re.I)
HINT_ITEMS = "One per line, for example:\n10 x EN8 rod 25 mm\n5 kg copper wire"
HINT_PRICED = "One per line, for example:\n10 x EN8 rod 25 mm @ 120"


def _money(currency, amount):
    return "%s %s" % (currency.name, "{:,.2f}".format(amount))


def _num(value):
    return ("%.3f" % value).rstrip("0").rstrip(".")


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    # ------------------------------------------------------------ items
    @api.model
    def _items(self, text, own_new=True):
        """[{qty, name, product_id, uom_id, price, label}] from lines of text."""
        out = []
        for raw in [t for t in re.split(r"[\n;]+", text or "") if t.strip()]:
            m = LINE.match(raw)
            if not m:
                raise UserError('I can\'t read "%s". Write the quantity first, like: 10 x EN8 rod 25 mm' % raw.strip()[:80])
            qty, name = plain_number(m["qty"]), m["name"].strip()
            price = plain_number(m["price"]) if m["price"] else None
            if not qty:
                raise UserError("The quantity must be more than zero: %s" % raw.strip()[:80])
            unit = self.env["uom.uom"].browse()
            first, _sep, rest = name.partition(" ")
            if rest and not m["x"]:
                unit = self.env["uom.uom"].search([("name", "=ilike", self._plain(first))], limit=1)
                if unit:
                    name = rest.strip()
            product = self._product(name)
            if product and unit and unit != product.uom_id:
                raise UserError("%s is counted in %s in Floor, not %s." % (product.display_name, product.uom_id.name, unit.name))
            if not product and not own_new:
                raise UserError("%s is not in Floor yet." % name)
            unit = product.uom_id or unit or self.env.ref("uom.product_uom_unit")
            out.append({"qty": qty, "name": product.display_name or name, "product_id": product.id, "uom_id": unit.id, "price": price,
                        "label": "%s %s%s" % (_num(qty), unit.name, " at %s each" % "{:,.2f}".format(price) if price else "")})
        if not out:
            raise UserError("Please list at least one item.")
        if len(out) > 40:
            raise UserError("Please send at most 40 items at a time.")
        seen = [i["product_id"] or i["name"].lower() for i in out]
        if len(set(seen)) < len(seen):
            raise UserError("The same item is listed twice. Please put it on one line.")
        return out

    @api.model
    def _plain(self, text):
        """Text safe inside a case-insensitive exact search."""
        return (text or "").strip().replace("\\", "").replace("%", "").replace("_", r"\_")

    @api.model
    def _product(self, name):
        """The one product this means, an empty record for a new item, or a question."""
        Product, exact = self.env["product.product"], self._plain(name)
        found = Product.search([("default_code", "=ilike", exact)], limit=2) or Product.search([("name", "=ilike", exact)], limit=6)
        if not found:
            m = re.match(r"^\[(.+?)\]", name)
            found = Product.search([("default_code", "=", m[1])], limit=2) if m else found
        want = words(name)
        if not found and want:
            pool = Product.search([("name", "ilike", max(want, key=len))], limit=200)
            found = pool.filtered(lambda p: want <= words("%s %s" % (p.default_code or "", p.display_name)))
        if len(found) > 1:
            raise UserError("Which one is %s? %s%s" % (
                name, "; ".join(found[:6].mapped("display_name")), "; and more" if len(found) > 6 else ""))
        return found

    @api.model
    def _make_products(self, items):
        """Add the items that are not in Floor yet, exactly as shown to the person. Runs with their own rights."""
        for item in items:
            if not item["product_id"]:
                product = self.env["product.product"].create({
                    "name": item["name"], "type": "consu", "uom_id": item["uom_id"], "purchase_ok": True, "sale_ok": False,
                    **({"is_storable": True} if "is_storable" in self.env["product.product"]._fields else {})})
                item["product_id"] = product.id
        return items

    @api.model
    def _item_rows(self, items):
        return [[i["name"] + ("" if i["product_id"] else " (new item, will be added)"), i["label"]] for i in items]

    # ------------------------------------------------------------ people and companies
    @api.model
    def _company_named(self, name, what="company"):
        """The one company or person this means."""
        Partner, name = self.env["res.partner"], (name or "").strip()
        exact = self._plain(name)
        found = Partner.search([("name", "=ilike", exact)], limit=6) or Partner.search([("email", "=ilike", exact)], limit=6)
        if not found:
            found = Partner.search([("name", "ilike", name), ("is_company", "=", True)], limit=7) or Partner.search([("name", "ilike", name)], limit=7)
        companies = found.commercial_partner_id
        if not companies:
            raise UserError("%s is not in Floor yet. Add it first with \"Add a %s\"." % (name, what))
        if len(companies) > 1:
            raise UserError("Which %s is %s? %s" % (what, name, "; ".join(companies[:6].mapped("display_name"))))
        return companies

    # ------------------------------------------------------------ sales: enquiry and draft quotation
    @api.model
    def _may(self, model):
        return model in self.env and self.env[model].has_access("create")

    @api.model
    def _forms(self, chat):
        forms = super()._forms(chat)
        if not chat._is_staff():
            return forms
        if self._may("crm.lead"):
            forms["new_enquiry"] = {
                "title": "New enquiry", "button": "Save the enquiry", "what": "Record a new sales enquiry from a customer.",
                "fields": [("company", "Company", "text", True), ("contact", "Contact person", "text", False), ("email", "Email", "email", False),
                           ("phone", "Phone", "phone", False), ("need", "What do they need?", "long", True)]}
        if self._may("sale.order"):
            forms["new_quote"] = {
                "title": "Draft quotation", "button": "Save the draft", "what": "Make a draft quotation for a customer already in Floor. It is not sent.",
                "hints": {"items": HINT_PRICED},
                "fields": [("customer", "Customer", "text", True), ("items", "Items with prices", "long", True),
                           ("reference", "Their reference", "text", False), ("by", "Delivery date", "date", False)]}
        return forms

    def _run_new_enquiry(self, chat, v):
        lead = self.env["crm.lead"].create({
            "name": "%s: %s" % (v["company"], v["need"].splitlines()[0][:60]), "type": "opportunity", "partner_name": v["company"],
            "contact_name": v.get("contact") or False, "email_from": v.get("email") or False, "phone": v.get("phone") or False,
            "description": v["need"], "user_id": self.env.uid})
        return "Saved the enquiry from %s. It is assigned to you." % v["company"], [self._open(lead)]

    def _check_new_quote(self, chat, v):
        customer = self._company_named(v["customer"], "customer")
        items = self._items(v["items"], own_new=False)
        rows = [["Customer", customer.display_name]] + self._item_rows(items)
        rows += [["No price given for", ", ".join(i["name"] for i in items if not i["price"]) + ". Floor's list price is used."]] if any(
            not i["price"] for i in items) else []
        rows += [[lab, v[k]] for k, lab in (("reference", "Their reference"), ("by", "Delivery date")) if v.get(k)]
        return rows, dict(v, customer_id=customer.id, items=items)

    def _run_new_quote(self, chat, v):
        order = self.env["sale.order"].create({
            "partner_id": v["customer_id"], "client_order_ref": v.get("reference") or False, "commitment_date": v.get("by") or False,
            "order_line": [(0, 0, dict({"product_id": i["product_id"], "product_uom_qty": i["qty"]},
                                       **({"price_unit": i["price"]} if i["price"] else {}))) for i in v["items"]]})
        return "Draft quotation %s is saved, %s with tax. Check it, then send it from the quotation." % (
            order.name, _money(order.currency_id, order.amount_total)), [self._open(order)]

    @api.model
    def _open(self, *records):
        return {"type": "links", "items": [
            {"label": "Open %s" % r.display_name, "url": "%s/odoo/%s/%s" % (
                self.env["ir.config_parameter"].sudo().get_str("web.base.url"), r._name, r.id)} for r in records if r]}
