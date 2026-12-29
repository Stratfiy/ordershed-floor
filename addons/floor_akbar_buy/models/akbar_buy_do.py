# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What Decibyl can do in buying. Each action is a form, a check against Floor, a Confirm button, then fixed code.

* It runs as the person, so Floor's rights, approval rules and accounting locks hold.
* `_check_<kind>` turns names into records and shows what will happen. `_run_<kind>` does exactly that, and stops
  if the document changed in between (`_unchanged`).
* It records payments that were already made. It never moves money.
"""
import re

from markupsafe import escape

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.floor_akbar.models.akbar_answer import words
from odoo.addons.floor_akbar.models.akbar_brain import plain_number
from odoo.addons.floor_akbar.models.akbar_items import HINT_ITEMS, _money, _num

YES = [("yes", "Yes"), ("no", "No")]


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    # ------------------------------------------------------------ the forms
    @api.model
    def _forms(self, chat):
        forms = super()._forms(chat)
        if chat._is_staff():
            forms.update(self._forms_for_buying())
        return forms

    @api.model
    def _pick_list(self, records):
        """Choices that start with the document number, so a person or the AI can name one."""
        return [(str(r.id), "%s: %s, %s" % (r.ref or r.name if r._name == "account.move" else r.name, r.partner_id.display_name or "",
                                            _money(r.currency_id, r.amount_total))) for r in records[:80]]

    @api.model
    def _forms_for_buying(self):
        PO = self.env["purchase.order"]
        forms = {"need": {
            "title": "Ask to buy", "button": "Send the request", "what": "Ask the buyers in our own team to buy something. No vendor is contacted.",
            "hints": {"items": HINT_ITEMS},
            "fields": [("items", "What is needed?", "long", True), ("needed_by", "Needed by", "date", False), ("reason", "What is it for?", "text", False)]}}
        approvals = self._my_approvals() if PO.has_access("read") else PO
        if approvals:
            forms["approve"] = {
                "title": "Approve or reject", "button": "Save my answer", "what": "Answer an approval that waits for this person.",
                "fields": [("order", "Order", self._pick_list(approvals), True), ("answer", "Your answer", [("approve", "Approve"), ("reject", "Reject")], True),
                           ("comment", "Comment (needed to reject)", "text", False)]}
        if self._buyer():
            needs = self.env["floor.need"].search([("refused", "=", False)], limit=60).filtered(lambda n: n.state in ("asked", "quotes"))
            rfqs = PO.search([("state", "in", ("draft", "sent"))], order="id desc", limit=80).filtered(lambda p: not p._floor_waits_for_approval())
            opened = self._open_orders()
            forms["vendor"] = {
                "title": "Add a vendor", "button": "Add the vendor", "what": "Add a new vendor to Floor.",
                "fields": [("name", "Vendor name", "text", True), ("email", "Email", "email", False), ("phone", "Phone", "phone", False),
                           ("gstin", "GSTIN", "text", False), ("city", "City", "text", False)]}
            forms["rfq"] = {
                "title": "Ask vendors for prices", "button": "Make the quotes", "what": "Make a price request (RFQ) for one or more vendors, and email it if wanted.",
                "hints": {"items": HINT_ITEMS, "vendors": "Names, separated by commas"},
                "fields": ([("need", "Buying request", [(str(n.id), "%s: %s" % (n.name, ", ".join(n.line_ids.mapped("name"))[:60])) for n in needs], False)] if needs else []) + [
                    ("items", "Items (leave empty to use the request's items)" if needs else "Items", "long", not needs),
                    ("vendors", "Vendors (up to 5)", "text", True), ("needed_by", "Needed by", "date", False), ("send", "Email it to them now?", YES, True)]}
            if rfqs:
                pick = self._pick_list(rfqs)
                forms["send"] = {"title": "Send to the vendor", "button": "Send the email", "what": "Email a price request that is already in Floor.",
                                 "fields": [("order", "Quote", pick, True)]}
                forms["prices"] = {
                    "title": "Enter a vendor's price", "button": "Save the prices", "what": "Record the price and date a vendor quoted.",
                    "hints": {"prices": "One price if there is one item.\nOr one per line: EN8 rod 25 mm @ 120"},
                    "fields": [("order", "Quote", pick, True), ("prices", "Price each, before tax", "long", True), ("arrives", "They deliver on", "date", False),
                               ("quote_no", "Their quote number", "text", False)]}
                forms["order"] = {
                    "title": "Confirm an order", "button": "Confirm the order", "what": "Turn a priced quote into a purchase order. Goes for approval first if a rule asks for it.",
                    "fields": [("order", "Quote", pick, True), ("others", "Other quotes for the same request", [("cancel", "Cancel them"), ("keep", "Keep them")], False),
                               ("send", "Email the order to the vendor?", YES, True)]}
            cancel = rfqs | opened.filtered(lambda p: not p.receipt_status or p.receipt_status == "pending")
            if cancel:
                forms["cancel_order"] = {"title": "Cancel a quote or order", "button": "Cancel it", "what": "Cancel a price request or an order with nothing received.",
                                         "fields": [("order", "Order", self._pick_list(cancel), True), ("reason", "Reason", "text", True)]}
            chase = opened | rfqs.filtered(lambda p: p.state == "sent")
            if chase:
                forms["chase"] = {"title": "Remind a vendor", "button": "Send the reminder", "what": "Email a vendor about a price or goods we wait for.",
                                  "fields": [("order", "Order", self._pick_list(chase), True), ("message", "Your message", "long", False)]}
        if PO.has_access("read") and self.env["stock.picking"].has_access("write"):
            opened = self._open_orders().filtered(lambda p: p.sudo().picking_ids.filtered(lambda k: k.state not in ("done", "cancel")))
            if opened:
                forms["receive"] = {
                    "title": "Receive goods", "button": "Receive into stock", "what": "Record goods that arrived for a purchase order, all or part.",
                    "hints": {"what": "all\nor one per line: 6 x EN8 rod 25 mm"},
                    "fields": [("order", "Order", self._pick_list(opened), True), ("what", "What arrived? (all, or list it)", "long", True),
                               ("lot", "Lot or heat number, if the item needs one", "text", False), ("paper", "Delivery note number", "text", False)]}
        if self._biller():
            to_bill = PO.search([("invoice_status", "=", "to invoice"), ("state", "=", "purchase")], order="id desc", limit=80)
            if to_bill:
                forms["bill"] = {
                    "title": "Enter a vendor's bill", "button": "Save the draft bill", "files": True, "what": "Make a draft bill from a purchase order and check it against the order and receipt.",
                    "fields": [("order", "Order", self._pick_list(to_bill), True), ("bill_no", "Bill number", "text", True), ("bill_date", "Bill date", "date", True),
                               ("total", "Total on the bill, with tax", "number", True)]}
            drafts, unpaid = self._draft_bills().filtered("ref"), self._unpaid_bills()
            if drafts:
                forms["post_bill"] = {"title": "Check and post a bill", "button": "Post the bill", "what": "Run the three-way match and post a draft bill.",
                                      "fields": [("bill", "Bill", self._pick_list(drafts), True)]}
            if unpaid and self.env["account.payment"].has_access("create"):
                journals = self.env["account.journal"].search([("type", "in", ("bank", "cash"))], limit=20)
                forms["paid"] = {
                    "title": "Record a payment made", "button": "Record the payment", "what": "Record in the books a payment to a vendor that was already made. It moves no money.",
                    "fields": [("bill", "Bill", self._pick_list(unpaid), True), ("amount", "Amount paid", "number", True), ("on", "Paid on", "date", True),
                               ("from", "Paid from", [(str(j.id), j.name) for j in journals], True), ("utr", "Bank reference (UTR)", "text", False)]}
        return forms

    # ------------------------------------------------------------ helpers
    @api.model
    def _one(self, model, value):
        record = self.env[model].browse(int(value)).exists()
        if not record or not record.has_access("read"):
            raise UserError("That document is no longer there.")
        return record

    @api.model
    def _mark(self, record):
        """What must still be true when Confirm is pressed."""
        return [record.state, round(record.amount_total, 2), record.partner_id.id]

    @api.model
    def _unchanged(self, record, mark):
        if self._mark(record) != mark:
            raise UserError("%s changed since I showed it to you. Please start again." % record.display_name)

    @api.model
    def _vendor_email(self, po):
        email = po.partner_id.email or po.partner_id.commercial_partner_id.email
        if not email:
            raise UserError("%s has no email address in Floor. Add it to the vendor first." % po.partner_id.display_name)
        return email

    @api.model
    def _email_order(self, po, xmlid):
        """Floor's own purchase email, with the PDF, logged on the order."""
        self._vendor_email(po)
        self.env.ref(xmlid).sudo().send_mail(po.id, force_send=False)
        if po.state == "draft":
            po.state = "sent"
        po.message_post(body="Emailed to %s through Decibyl by %s." % (po.partner_id.email or po.partner_id.commercial_partner_id.email, self.env.user.name))

    @api.model
    def _lines(self, po):
        return po.order_line.filtered(lambda l: not l.display_type)

    @api.model
    def _line_named(self, lines, name):
        """The one order line a typed name means."""
        said, want = name.strip().lower(), words(name)
        hit = lines.filtered(lambda l: said in ((l.product_id.default_code or "").lower(), (l.product_id.name or "").lower(), (l.product_id.display_name or "").lower()))
        hit = hit or lines.filtered(lambda l: want and want <= words("%s %s" % (l.product_id.display_name, l.name)))
        if len(hit) != 1:
            raise UserError("%s on this order? It has: %s" % (
                "Which item is %s" % name if hit else "I can't find %s" % name, "; ".join(l.product_id.display_name or l.name for l in lines)))
        return hit

    # ------------------------------------------------------------ 1. the request
    def _check_need(self, chat, v):
        items = self._items(v["items"])
        rows = [[i["name"] + ("" if i["product_id"] else " (not in Floor yet)"), i["label"]] for i in items]
        rows += [[lab, v[k]] for k, lab in (("needed_by", "Needed by"), ("reason", "For")) if v.get(k)]
        return rows, dict(v, items=items)

    @api.model
    def _new_need(self, items, v):
        return self.env["floor.need"].create({
            "needed_by": v.get("needed_by") or False, "reason": v.get("reason") or False,
            "line_ids": [(0, 0, {"product_id": i["product_id"] or False, "name": i["name"], "quantity": i["qty"], "uom_id": i["uom_id"]}) for i in items]})

    def _run_need(self, chat, v):
        need = self._new_need(v["items"], v)
        buyers = self.env.ref("purchase.group_purchase_manager").sudo().user_ids.filtered(lambda u: u.active and self.env.company in u.company_ids and u._is_internal())
        for user in (buyers - self.env.ref("base.user_root"))[:3]:
            need.sudo().activity_schedule("mail.mail_activity_data_todo", summary="Buy for %s" % need.user_id.name, user_id=user.id,
                                          date_deadline=min(need.needed_by or fields.Date.today(), fields.Date.today()))
        cards = [self._open(need)]
        if self._buyer():
            cards.append({"type": "buttons", "items": [{"label": "Ask vendors for prices", "form": "rfq", "values": {"need": str(need.id)}}]})
        return "%s is with the buyers." % need.name, cards

    # ------------------------------------------------------------ vendors
    def _check_vendor(self, chat, v):
        twin = self.env["res.partner"].search([("name", "=ilike", self._plain(v["name"]))], limit=1)
        gstin = (v.get("gstin") or "").replace(" ", "").upper()
        twin = twin or (self.env["res.partner"].search([("vat", "=", gstin), ("parent_id", "=", False)], limit=1) if gstin else twin)
        if twin:
            raise UserError("%s is already in Floor." % twin.display_name)
        rows = [[lab, v[k]] for k, lab in (("name", "Name"), ("email", "Email"), ("phone", "Phone"), ("city", "City")) if v.get(k)]
        return rows + ([["GSTIN", gstin]] if gstin else []), dict(v, gstin=gstin)

    def _run_vendor(self, chat, v):
        vendor = self.env["res.partner"].create({
            "name": v["name"], "is_company": True, "supplier_rank": 1, "email": v.get("email") or False, "phone": v.get("phone") or False,
            "vat": v.get("gstin") or False, "city": v.get("city") or False, "country_id": self.env.company.country_id.id})
        return "%s is added." % vendor.name, [self._open(vendor)]

    # ------------------------------------------------------------ 2. asking for prices
    def _check_rfq(self, chat, v):
        need = self._one("floor.need", v["need"]) if v.get("need") else self.env["floor.need"]
        if v.get("items"):
            items = self._items(v["items"])
        elif need:
            items = [{"qty": l.quantity, "name": l.name, "product_id": l.product_id.id, "uom_id": l.uom_id.id, "price": None,
                      "label": "%s %s" % (_num(l.quantity), l.uom_id.name)} for l in need.line_ids]
        else:
            raise UserError("Please list the items, or choose a buying request.")
        names = [n.strip() for n in re.split(r"[,;\n]+", v["vendors"]) if n.strip()]
        if len(names) > 5:
            raise UserError("Please ask at most 5 vendors at a time.")
        vendors = self.env["res.partner"]
        for name in names:
            vendors |= self._company_named(name, "vendor")
        if v["send"] == "yes":
            bare = vendors.filtered(lambda p: not p.email)
            if bare:
                raise UserError("No email address in Floor for: %s. Add it, or choose not to email now." % ", ".join(bare.mapped("name")))
        asked = need.purchase_ids.filtered(lambda p: p.state != "cancel").partner_id.commercial_partner_id & vendors
        if asked:
            raise UserError("%s was already asked for %s." % (", ".join(asked.mapped("name")), need.name))
        by = v.get("needed_by") or fields.Date.to_string(need.needed_by) if need.needed_by or v.get("needed_by") else False
        rows = self._item_rows(items) + [["Vendors", "\n".join("%s%s" % (p.display_name, " <%s>" % p.email if v["send"] == "yes" else "") for p in vendors)]]
        rows += [["Needed by", by]] if by else []
        rows += [["Email now", "Yes, with the PDF" if v["send"] == "yes" else "No"]]
        return rows, {"need": need.id, "items": items, "vendors": vendors.ids, "needed_by": by, "send": v["send"]}

    def _run_rfq(self, chat, v):
        items = self._make_products(v["items"])
        need = self.env["floor.need"].browse(v["need"]) if v["need"] else self._new_need(items, v)
        orders = self.env["purchase.order"]
        for vendor in self.env["res.partner"].browse(v["vendors"]):
            order = self.env["purchase.order"].create({
                "partner_id": vendor.id, "origin": need.name, "floor_need_id": need.id, "floor_no_date": not v["needed_by"], "user_id": self.env.uid,
                "order_line": [(0, 0, dict({"product_id": i["product_id"], "product_qty": i["qty"]},
                                           **({"date_planned": "%s 12:00:00" % v["needed_by"]} if v["needed_by"] else {}))) for i in items]})
            order.order_line.price_unit = 0.0  # we ask, so an old price must not go out as if it were agreed
            orders |= order
            if v["send"] == "yes":
                self._email_order(order, "purchase.email_template_edi_purchase")
        buttons = [{"label": "Enter price: %s" % o.partner_id.display_name, "form": "prices", "values": {"order": str(o.id)}} for o in orders]
        return "%s %s for %s. Enter each price when it comes, then I'll compare them." % (
            ", ".join(orders.mapped("name")), "sent" if v["send"] == "yes" else "made, not sent", need.name), [
                self._open(need, *orders), {"type": "buttons", "items": buttons}]

    def _check_send(self, chat, v):
        po = self._one("purchase.order", v["order"])
        return [["Quote", po.name], ["To", "%s <%s>" % (po.partner_id.display_name, self._vendor_email(po))],
                ["Items", "\n".join("%s x %s" % (_num(l.product_qty), l.product_id.display_name or l.name) for l in self._lines(po))]], dict(v, mark=self._mark(po))

    def _run_send(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        self._email_order(po, "purchase.email_template_edi_purchase")
        return self._order_done(po, "%s is on its way to %s." % (po.name, po.partner_id.display_name))

    # ------------------------------------------------------------ 3. prices and comparing
    def _check_prices(self, chat, v):
        po = self._one("purchase.order", v["order"])
        lines, prices = self._lines(po), {}
        typed = [t.strip() for t in re.split(r"[\n;]+", v["prices"]) if t.strip()]
        for text in typed:
            m = re.match(r"^(?:(?P<name>.+?)\s*[@=:]\s*)?(?:rs\.?|inr|₹)?\s*(?P<price>\d[\d,]*(?:\.\d+)?)\s*(?:each|/-)?$", text, re.I)
            if not m or not plain_number(m["price"]):
                raise UserError('I can\'t read "%s". Write it like: EN8 rod 25 mm @ 120' % text[:80])
            if not m["name"] and len(lines) != 1:
                raise UserError("This quote has %d items. Give a price for each: %s" % (len(lines), "; ".join(l.product_id.display_name for l in lines)))
            line = self._line_named(lines, m["name"]) if m["name"] else lines
            prices[str(line.id)] = plain_number(m["price"])
        left = lines.filtered(lambda l: str(l.id) not in prices and not l.price_unit)
        rows = [["Quote", "%s, %s" % (po.name, po.partner_id.display_name)]]
        rows += [[l.product_id.display_name or l.name, "%s x %s = %s before tax" % (
            _num(l.product_qty), "{:,.2f}".format(prices[str(l.id)]), _money(po.currency_id, l.product_qty * prices[str(l.id)]))] for l in lines if str(l.id) in prices]
        rows += [["No price yet", ", ".join(left.mapped("product_id.display_name"))]] if left else []
        rows += [[lab, v[k]] for k, lab in (("arrives", "They deliver on"), ("quote_no", "Their quote number")) if v.get(k)]
        return rows, dict(v, prices=prices, complete=not left, mark=self._mark(po))

    def _run_prices(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        for line in self._lines(po):
            vals = {"price_unit": v["prices"][str(line.id)]} if str(line.id) in v["prices"] else {}
            if v.get("arrives"):
                vals["date_planned"] = "%s 12:00:00" % v["arrives"]
            if vals:
                line.write(vals)
        po.write(dict({"floor_priced_on": fields.Date.context_today(self) if v["complete"] else False},
                      **({"floor_no_date": False} if v.get("arrives") else {}), **({"partner_ref": v["quote_no"]} if v.get("quote_no") else {})))
        text, cards = self._order_done(po, "Saved the price from %s: %s with tax." % (po.partner_id.display_name, _money(po.currency_id, po.amount_total)))
        rivals = po.floor_need_id.purchase_ids.filtered(lambda p: p.state in ("draft", "sent"))
        if len(rivals) > 1:
            cards.append({"type": "buttons", "items": [{"label": "Compare the quotes", "do": "compare:%d" % po.floor_need_id.id}]})
        return text, cards

    # ------------------------------------------------------------ 4. order and approval
    def _check_order(self, chat, v):
        po = self._one("purchase.order", v["order"])
        bare = self._lines(po).filtered(lambda l: l.price_unit <= 0)
        if bare or not self._lines(po):
            raise UserError("Enter the vendor's price first%s." % (" for: %s" % ", ".join(bare.mapped("product_id.display_name")) if bare else ""))
        rivals = po.floor_need_id.purchase_ids.filtered(lambda p: p.state in ("draft", "sent") and p != po)
        rows = [["Vendor", po.partner_id.display_name]]
        rows += [[l.product_id.display_name or l.name, "%s x %s" % (_num(l.product_qty), "{:,.2f}".format(l.price_unit))] for l in self._lines(po)]
        rows += [["Total with tax", _money(po.currency_id, po.amount_total)], ["Goods due", fields.Date.to_string(po._floor_due()) if po._floor_due() else "No date given. Ask the vendor for one"]]
        gate = self._needs_approval(po)
        if gate:
            rows.append(["Approval", "Needed first. This sends it to the approver; no order goes out yet."])
        else:
            if rivals:
                rows.append(["Other quotes", "%s: %s" % ("Cancelled" if v.get("others") == "cancel" else "Kept open", ", ".join("%s (%s)" % (r.name, r.partner_id.display_name) for r in rivals))])
            rows.append(["Email", "%s <%s>" % (po.partner_id.display_name, self._vendor_email(po)) if v["send"] == "yes" else "Not now"])
        return rows, dict(v, mark=self._mark(po), rivals=rivals.ids if v.get("others") == "cancel" else [], gate=gate)

    @api.model
    def _needs_approval(self, po):
        """An approval rule applies and nobody has been asked yet."""
        return bool("need_validation" in po._fields and po.need_validation)

    def _run_order(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        if self._needs_approval(po) != v["gate"]:
            raise UserError("The approval rules changed since I showed it to you. Please start again.")
        if v["gate"]:
            po.request_validation()
            return self._order_done(po, "%s is sent for approval." % po.name)
        po.button_confirm()
        if po.state == "to approve":
            return self._order_done(po, "%s waits for a purchase manager's approval." % po.name)
        text = "%s is confirmed with %s." % (po.name, po.partner_id.display_name)
        rivals = self.env["purchase.order"].browse(v["rivals"]).exists().filtered(lambda p: p.state in ("draft", "sent"))
        if rivals:
            rivals.button_cancel()
            text += " Cancelled: %s." % ", ".join(rivals.mapped("name"))
        if v["send"] == "yes":
            self._email_order(po, "purchase.email_template_edi_purchase_done")
            text += " The order is on its way by email."
        return self._order_done(po, text)

    def _check_approve(self, chat, v):
        po = self._one("purchase.order", v["order"])
        if po not in self._my_approvals():
            raise UserError("%s does not wait for your approval." % po.name)
        if v["answer"] == "reject" and not v.get("comment"):
            raise UserError("Please say why you reject it, so it can be put right.")
        rows = [["Order", po.name], ["Vendor", po.partner_id.display_name]]
        rows += [[l.product_id.display_name or l.name, "%s x %s" % (_num(l.product_qty), "{:,.2f}".format(l.price_unit))] for l in self._lines(po)]
        return rows + [["Total with tax", _money(po.currency_id, po.amount_total)], ["Your answer", "Approve" if v["answer"] == "approve" else "Reject"]] + (
            [["Comment", v["comment"]]] if v.get("comment") else []), dict(v, mark=self._mark(po))

    def _run_approve(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        if po not in self._my_approvals():
            raise UserError("%s does not wait for your approval any more." % po.name)
        if po.state == "to approve":  # Odoo's own two-step rule
            if v["answer"] == "approve":
                po.button_approve()
            else:
                po.message_post(body="Rejected: %s" % v["comment"])
                po.button_cancel()
        else:
            reviews = po.review_ids.filtered(lambda r: r.status == "pending" and self.env.user in r.reviewer_ids)
            if v.get("comment"):
                reviews.write({"comment": v["comment"]})
            po._validate_tier(reviews) if v["answer"] == "approve" else po._rejected_tier(reviews)
            po.invalidate_recordset()
        return self._order_done(po, "%s %s." % (po.name, "approved" if v["answer"] == "approve" else "rejected"))

    def _check_cancel_order(self, chat, v):
        po = self._one("purchase.order", v["order"])
        told = " The vendor is not told: send them a message too." if po.state != "draft" else ""
        return [["Cancel", "%s, %s, %s" % (po.name, po.partner_id.display_name, _money(po.currency_id, po.amount_total))], ["Reason", v["reason"] + told]], dict(v, mark=self._mark(po))

    def _run_cancel_order(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        po.button_cancel()
        po.message_post(body="Cancelled through Decibyl: %s" % v["reason"])
        return "%s is cancelled." % po.name, [self._open(po)]

    def _check_chase(self, chat, v):
        po = self._one("purchase.order", v["order"])
        text = v.get("message") or (
            "Could you please send us your price for %s?" % po.name if po.state != "purchase" else
            "Could you please confirm when we will receive the goods for our order %s%s?" % (
                po.name, ", due on %s" % po._floor_due().strftime("%d %b %Y") if po._floor_due() else ""))
        return [["To", "%s <%s>" % (po.partner_id.display_name, self._vendor_email(po))], ["About", po.name], ["Message", text]], dict(v, message=text, mark=self._mark(po))

    def _run_chase(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        me = self.env.user
        self.env["mail.mail"].sudo().create({
            "subject": "%s: %s" % (self.env.company.name, po.name), "email_to": self._vendor_email(po),
            "email_from": self.env["ir.mail_server"].sudo()._get_default_from_address() or me.email_formatted, "reply_to": me.email_formatted or self.env.company.email,
            "model": "purchase.order", "res_id": po.id,
            "body_html": "<p>Hello,</p><p>%s</p><p>Regards,<br/>%s<br/>%s</p>" % (escape(v["message"]).replace("\n", "<br/>"), escape(me.name), escape(self.env.company.name)),
        })
        po.message_post(body="Reminder emailed to the vendor: %s" % v["message"])
        return "The reminder is on its way to %s. Replies come to you." % po.partner_id.display_name, [self._open(po)]

    # ------------------------------------------------------------ 5. goods in
    @api.model
    def _incoming(self, po):
        ready = po.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
        if len(ready) != 1:
            raise UserError("%s has %s. Please receive it on the order's own page." % (po.name, "%d open receipts" % len(ready) if ready else "nothing left to receive"))
        return ready

    def _check_receive(self, chat, v):
        po = self._one("purchase.order", v["order"])
        picking, got = self._incoming(po), {}
        moves = picking.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
        if v["what"].strip().lower() in ("all", "everything", "full", "all of it"):
            got = {m.id: m.product_uom_qty for m in moves}
        else:
            for item in self._items(v["what"], own_new=False):
                move = moves.filtered(lambda m: m.product_id.id == item["product_id"])
                if len(move) != 1:
                    raise UserError("%s is not waiting on %s. It has: %s" % (item["name"], po.name, "; ".join(moves.mapped("product_id.display_name"))))
                if move.uom_id.compare(item["qty"], move.product_uom_qty) > 0:
                    raise UserError("%s: only %s are waiting, not %s. For extra goods, change the order first." % (item["name"], _num(move.product_uom_qty), _num(item["qty"])))
                got[move.id] = item["qty"]
        arrived = moves.filtered(lambda m: got.get(m.id))
        serial, lots = arrived.filtered(lambda m: m.product_id.tracking == "serial"), arrived.filtered(lambda m: m.product_id.tracking == "lot")
        if serial:
            raise UserError("%s needs a serial number for each piece. Please receive it on the receipt page." % ", ".join(serial.mapped("product_id.display_name")))
        if lots and not v.get("lot"):
            raise UserError("Please give the lot or heat number for %s." % ", ".join(lots.mapped("product_id.display_name")))
        if len(lots) > 1:
            raise UserError("These have their own lot numbers, so receive them one at a time: %s" % ", ".join(lots.mapped("product_id.display_name")))
        rows = [["Order", "%s, %s" % (po.name, po.partner_id.display_name)]]
        part = False
        for m in moves:
            left = m.product_uom_qty - got.get(m.id, 0)
            part = part or left > 0
            rows.append([m.product_id.display_name, "%s of %s%s" % (_num(got.get(m.id, 0)), _num(m.product_uom_qty), ", %s still to come" % _num(left) if left > 0 else "")])
        rows += [["Lot or heat number", "%s, for %s" % (v["lot"], lots.product_id.display_name)]] if lots else []
        rows += [["Delivery note", v["paper"]]] if v.get("paper") else []
        return rows, dict(v, lot_move=lots.id, picking=picking.id, got={str(k): q for k, q in got.items()}, waiting={str(m.id): m.product_uom_qty for m in moves})

    def _run_receive(self, chat, v):
        po = self._one("purchase.order", v["order"])
        picking = self._incoming(po)
        moves = picking.move_ids.filtered(lambda m: m.state not in ("done", "cancel"))
        if picking.id != v["picking"] or {str(m.id): m.product_uom_qty for m in moves} != v["waiting"]:
            raise UserError("The receipt changed since I showed it to you. Please start again.")
        for move in moves:
            qty = v["got"].get(str(move.id), 0)
            move.quantity = qty
            if qty and move.id == v["lot_move"]:
                move.move_line_ids.write({"lot_name": v["lot"]})
            move.picked = bool(qty)
        done = picking.with_context(skip_backorder=True, picking_ids_not_to_backorder=[]).button_validate()
        if picking.state != "done":
            name = (done or {}).get("name") if isinstance(done, dict) else None
            raise UserError("Floor needs one more answer%s before it can receive this. Please finish it on the receipt page." % (" (%s)" % name if name else ""))
        if v.get("paper"):
            picking.message_post(body="Vendor's delivery note: %s" % v["paper"])
        text = "Received into stock (%s)." % picking.name
        checks = picking.qc_inspections_ids.filtered(lambda i: i.state not in ("success", "failed", "canceled")) if "qc_inspections_ids" in picking._fields else []
        if checks:
            text += " Inspection is waiting: %s." % ", ".join(checks.mapped("name"))
        return self._order_done(po, text)

    # ------------------------------------------------------------ 6. the bill
    def _check_bill(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self.env["account.move"]._floor_bill_twice(po.partner_id, v["bill_no"])
        if v["bill_date"] > fields.Date.to_string(fields.Date.context_today(self)):
            raise UserError("The bill date is in the future. Please check it.")
        due, paper = po._floor_to_bill(), float(v["total"])
        if not due:
            raise UserError("Nothing on %s can be billed yet. Receive the goods first." % po.name)
        gap = paper - due
        files = chat._files().filtered(lambda f: not f.description)
        rows = [["Order", "%s, %s" % (po.name, po.partner_id.display_name)], ["Bill", "%s of %s" % (v["bill_no"], v["bill_date"])],
                ["Total on the bill", _money(po.currency_id, paper)], ["Floor expects", _money(po.currency_id, due)],
                ["Check", "They agree" if abs(gap) <= 1.0 else "They differ by %s. It is saved as a draft and I won't post it until this is solved." % _money(po.currency_id, abs(gap))],
                ["Paper", ", ".join(files.mapped("name")) or "None attached"]]
        return rows, dict(v, mark=self._mark(po), due=due, files=files.ids)

    def _run_bill(self, chat, v):
        po = self._one("purchase.order", v["order"])
        self._unchanged(po, v["mark"])
        if po._floor_to_bill() != v["due"]:
            raise UserError("What can be billed on %s changed since I showed it to you. Please start again." % po.name)
        self.env["account.move"]._floor_bill_twice(po.partner_id, v["bill_no"])
        before = po.invoice_ids
        po.action_create_invoice()
        bill = po.invoice_ids - before
        bill.write({"ref": v["bill_no"], "invoice_date": v["bill_date"], "floor_paper_total": float(v["total"])})
        for f in chat._files().filtered(lambda f: f.id in v["files"]):
            f.copy({"res_model": "account.move", "res_id": bill.id})
            f.description = "Used for bill %s" % v["bill_no"]
        _rows, problems = bill._floor_match()
        if problems:
            bill.activity_schedule("mail.mail_activity_data_todo", summary="Bill does not match", note="<br/>".join(str(escape(p)) for p in problems), user_id=(po.user_id or self.env.user).id)
        return self._order_done(po, "Draft bill %s is saved.%s" % (v["bill_no"], " %s" % " ".join(problems) if problems else " It matches the order and the receipt."))

    def _check_post_bill(self, chat, v):
        bill = self._one("account.move", v["bill"])
        rows, problems = bill._floor_match()
        if problems:
            raise UserError("I can't post %s yet. %s" % (bill.ref or bill.display_name, " ".join(problems)))
        return [["Bill", "%s, %s" % (bill.ref, bill.partner_id.display_name)]] + rows + [
            ["Total with tax", _money(bill.currency_id, bill.amount_total)], ["Check", "Order, receipt and bill agree"]], dict(v, mark=self._mark(bill))

    def _run_post_bill(self, chat, v):
        bill = self._one("account.move", v["bill"])
        self._unchanged(bill, v["mark"])
        _rows, problems = bill._floor_match()
        if problems:
            raise UserError("I can't post it. %s" % " ".join(problems))
        bill.action_post()
        order = bill.invoice_line_ids.purchase_line_id.order_id[:1]
        return self._order_done(order, "Bill %s is posted. It is due on %s." % (bill.ref, fields.Date.to_string(bill.invoice_date_due)))

    # ------------------------------------------------------------ 7. paid
    def _check_paid(self, chat, v):
        bill, amount = self._one("account.move", v["bill"]), float(v["amount"])
        if bill.currency_id.compare_amounts(amount, bill.amount_residual) > 0:
            raise UserError("Only %s is left to pay on this bill." % _money(bill.currency_id, bill.amount_residual))
        if v["on"] > fields.Date.to_string(fields.Date.context_today(self)):
            raise UserError("The payment date is in the future. Record it after it is paid.")
        left = bill.amount_residual - amount
        return [["Bill", "%s, %s" % (bill.ref or bill.name, bill.partner_id.display_name)], ["Paid", "%s on %s" % (_money(bill.currency_id, amount), v["on"])],
                ["From", self.env["account.journal"].browse(int(v["from"])).name], ["Left to pay", _money(bill.currency_id, left)]] + (
                    [["Bank reference", v["utr"]]] if v.get("utr") else []) + [["Please note", "This records a payment you already made. It moves no money."]], dict(
                        v, mark=self._mark(bill), left=bill.amount_residual)

    def _run_paid(self, chat, v):
        bill = self._one("account.move", v["bill"])
        self._unchanged(bill, v["mark"])
        if bill.currency_id.compare_amounts(bill.amount_residual, v["left"]):
            raise UserError("The bill was paid or changed since I showed it to you. Please start again.")
        self.env["account.payment.register"].with_context(active_model="account.move", active_ids=bill.ids).create({
            "amount": float(v["amount"]), "payment_date": v["on"], "journal_id": int(v["from"]),
            "communication": v.get("utr") or bill.ref or bill.name, "payment_difference_handling": "open"})._create_payments()
        order = bill.invoice_line_ids.purchase_line_id.order_id[:1]
        text = "Recorded %s to %s." % (_money(bill.currency_id, float(v["amount"])), bill.partner_id.display_name)
        return self._order_done(order, text) if order and order.has_access("read") else (text, [self._open(bill)])
