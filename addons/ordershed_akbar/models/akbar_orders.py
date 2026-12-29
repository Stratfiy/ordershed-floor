# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Decibyl for visitors, buyers and suppliers.

A person sees records only after signing in, or after typing the code we emailed them. Records are then
found by who they are, here in code; the AI cannot widen that. Suppliers never see buyers, buyers never
see suppliers or our costs.
"""
from markupsafe import Markup, escape

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.floor_akbar.models.akbar_answer import words

from .order_path import SHOP_STEPS, STEPS

SITE = "https://www.ordershed.com"
ABOUT = [
    ("question", "A question"), ("change", "A change to the order"),
    ("arrived", "The parts have arrived"), ("problem", "Something is wrong with the parts"),
]


def _html(text):
    return Markup("<br/>").join(escape(line) for line in (text or "").splitlines())


class AkbarBrain(models.AbstractModel):
    _inherit = "akbar.brain"

    # ------------------------------------------------------------ who may see what
    @api.model
    def _company_of(self, chat):
        return chat.partner_id.sudo().commercial_partner_id

    @api.model
    def _reach(self, chat):
        """Contacts whose records this person may see: the whole company with a login (as on the portal) or
        for the company's own address; otherwise only what is in their own name."""
        person = chat.partner_id.sudo()
        if not person:
            return person
        company = person.commercial_partner_id
        if chat.user_id or person == company or person.user_ids.filtered("active"):
            return self.env["res.partner"].sudo().search([("id", "child_of", company.id)])
        return person

    @api.model
    def _supplier_of(self, chat):
        """The supplier company, if this person speaks for one."""
        company = self._company_of(chat)
        return company if company.os_supplier_type and company in self._reach(chat) else company.browse()

    @api.model
    def _is_buyer(self, chat):
        return bool(chat.partner_id) and not self._company_of(chat).os_is_supplier_only()

    @api.model
    def _orders(self, chat):
        if chat._is_staff() or not chat.partner_id:
            return self.env["sale.order"].sudo()
        return self.env["sale.order"].sudo().search(
            [("partner_id", "in", self._reach(chat).ids), ("state", "!=", "cancel"),
             "|", ("state", "!=", "draft"), ("os_from_portal", "=", True)], order="id desc", limit=30)

    @api.model
    def _enquiries(self, chat):
        """Enquiries sent from this checked email that are not an order yet."""
        if not chat.email or chat._is_staff():
            return self.env["crm.lead"].sudo()
        leads = self.env["crm.lead"].sudo().search([("email_normalized", "=", chat.email)], order="id desc", limit=10)
        return leads.filtered(lambda l: not l.tag_ids.filtered(lambda t: t.name in ("Supplier sign-up", "Buyer sign-up", "Floor interest")))

    @api.model
    def _shop_orders(self, chat):
        supplier = self._supplier_of(chat)
        PO = self.env["purchase.order"].sudo()
        return PO.search([("partner_id", "child_of", supplier.id), ("state", "in", ("purchase", "done"))], order="id desc", limit=30) if supplier else PO

    @api.model
    def _open_jobs(self, chat):
        supplier = self._supplier_of(chat)
        return self.env["os.supplier.job"].jobs_for(supplier) if supplier else self.env["os.supplier.job"].sudo()

    @api.model
    def _pick(self, records, text, *fields_):
        """The one record a person means by a number such as S00012, or nothing."""
        text = (text or "").strip().lower()
        same = records.filtered(lambda r: any((r[f] or "").strip().lower() == text for f in ("name",) + fields_)) if text else records
        return same if len(same) == 1 else records.browse()

    # ------------------------------------------------------------ greeting and buttons
    @api.model
    def _from_supplier_page(self, chat):
        return any(p in (chat.page or "") for p in ("/sell", "/apply", "/for-manufacturers", "/suppliers", "/jobs-for"))

    @api.model
    def _about(self, chat):
        if chat._is_staff():
            return super()._about(chat) + [
                "Every buyer order follows 12 fixed steps: %s." % ", ".join(s[1] for s in STEPS)]
        lines = [
            "You are Decibyl, OrderShed's assistant on its website and portal. OrderShed is an Indian company that gives buyers one "
            "point of contact for custom parts made to drawing and for standard parts, using a network of suppliers.",
            "Every order follows 12 fixed steps: %s." % ", ".join(s[1] for s in STEPS),
            "Do not name partner shops or say where they are. Never tell a supplier who the buyer is, or a buyer who makes the part. "
            "Do not promise orders to suppliers.",
            "A rough estimate may be given only with the rough_estimate tool. Always say it is a rough estimate, not a quote.",
        ]
        if not chat.partner_id and not chat.email:
            return lines + ["This is a visitor. You do not know who they are. To see orders, quotes or enquiries they must check their "
                            "email with a code; the look-ups show them how. Do not ask for the code in the chat text."]
        who = []
        if self._is_buyer(chat):
            who.append("a buyer")
        if self._supplier_of(chat):
            who.append("a supplier")
        return lines + ["This person is %s (%s), %s. Their identity is checked." % (
            chat.partner_id.name or chat.email, self._company_of(chat).name or "company not known", " and ".join(who) or "a contact")]

    @api.model
    def _hello(self, chat):
        if chat._is_staff():
            return super()._hello(chat)
        if not chat.partner_id and not chat.email:
            page = chat.page or ""
            if self._from_supplier_page(chat):
                return "Hello, I'm Decibyl. I can help you join as a supplier, find open jobs and send your price.", []
            if "/quote" in page or "/upload" in page:
                return "Hello, I'm Decibyl. Tell me about the part, or attach the drawing, and I'll check what we need to price it.", []
            return "Hello, I'm Decibyl. I can take your requirement, check a drawing, or show where your order is.", []
        name = (chat.partner_id.name or "").split(" ")[0]
        news = self._news(chat)
        hello = "Hello%s. " % (" " + name if name and not chat.partner_id.is_company else "")
        if news:
            return hello + "Here is what needs you.", [{"type": "list", "rows": news}]
        if not self._orders(chat) and not self._enquiries(chat) and not self._supplier_of(chat):
            return hello + "Your email is checked. I don't see an order or enquiry under it yet.", []
        return hello + "Nothing is waiting for you right now. What do you need?", []

    @api.model
    def _news(self, chat):
        """What waits for this person, from the records only."""
        rows = []
        for so in self._orders(chat)[:15]:
            path = so.os_path()
            if path["problem"]:
                rows.append([so.name, path["problem"]])
            elif path["key"] == "quoted":
                rows.append([so.name, "Your quote is ready to approve"])
            elif path["key"] == "shipped":
                rows.append([so.name, "Shipped. Tell us when it arrives"])
        for po in self._shop_orders(chat)[:15]:
            view = po.os_shop_view()
            if view["status"] == "Order confirmed":
                rows.append([po.name, "Tell us when the material arrives or work starts"])
            elif view["your_next_step"] == "Upload your invoice on the order page":
                rows.append([po.name, "Received. Please upload your invoice"])
        quoted = self._supplier_of(chat).os_quote_ids.job_id
        fresh = self._open_jobs(chat).filtered(lambda j: not j.is_sample) - quoted
        if fresh:
            rows.append(["%d open job%s" % (len(fresh), "" if len(fresh) == 1 else "s"), "You have not quoted yet"])
        return rows[:6]

    @api.model
    def _menu(self, chat):
        if chat._is_staff():
            return super()._menu(chat) + [{"label": "Orders that are stuck", "do": "stuck"}]
        if not chat.partner_id and not chat.email:
            items = [{"label": "Send a requirement", "form": "enquiry"}, {"label": "Track my order", "do": "track"}]
            supplier = [{"label": "I'm a supplier", "do": "supplier"}]
            items = supplier + items if self._from_supplier_page(chat) else items + supplier
            return items + [{"label": "Talk to a person", "form": "person"}]
        items = []
        if self._supplier_of(chat):
            items += [{"label": "Open jobs", "do": "jobs"}]
            if self._shop_orders(chat):
                items += [{"label": "My shop orders", "do": "shop_orders"}, {"label": "Send an update", "form": "shop_update"}]
        if self._is_buyer(chat) or not chat.partner_id:
            items += [{"label": "Send a requirement", "form": "enquiry"}, {"label": "My orders", "do": "track"}]
        return items + [{"label": "Talk to a person", "form": "person"}]

    # ------------------------------------------------------------ buttons
    def _do_track(self, chat):
        if not chat.partner_id and not chat.email:
            return "To show your orders I first check your email. I'll send you a six-digit code.", [{"type": "verify"}]
        orders, leads = self._orders(chat), self._enquiries(chat)
        if not orders and not leads:
            return "I don't see an order or enquiry under your email yet.", [{"type": "buttons", "items": self._menu(chat)}]
        if len(orders) == 1 and not leads:
            return self._do_order(chat, str(orders.id))
        rows = [[so.name, so.os_step + (" (your ref. %s)" % so.client_order_ref if so.client_order_ref else "")] for so in orders[:10]]
        rows += [[lead.name, "With our team since %s" % fields.Date.to_string(lead.create_date.date())] for lead in leads[:5]]
        return "These are yours.", [{"type": "list", "rows": rows}, {"type": "buttons", "items": [
            {"label": "Open %s" % so.name, "do": "order:%d" % so.id} for so in orders[:6]]}]

    def _do_order(self, chat, order_id=""):
        order = self._orders(chat).filtered(lambda o: str(o.id) == order_id)
        if not order:
            raise UserError("That order is not available here.")
        view = order.os_buyer_view()
        text = "%s is at step %s." % (order.name, view["step"])
        for extra in (view["problem"], view["your_next_step"]):
            text += " " + extra if extra else ""
        for ship in view["shipments"]:
            if ship["tracking"]:
                text += " Sent on %s with %s, tracking no. %s." % (ship["on"], ship["carrier"] or "the transporter", ship["tracking"])
        return text, self._order_cards(view) + [{"type": "buttons", "items": [
            {"label": "Ask or report about this order", "form": "order_note"}]}]

    @api.model
    def _order_cards(self, view):
        links = [{"label": "Open %s" % view["order"], "url": view["page"]}]
        links += [{"label": d["label"], "url": d["url"]} for d in view["documents"][:8]]
        return [{"type": "steps", "title": view["order"], "steps": view["steps"]}, {"type": "links", "items": links}]

    def _do_supplier(self, chat):
        return ("New here? Sign up free, then you can see jobs and send your price. Already signed up? Check your email and "
                "I'll show your jobs and orders."), [
            {"type": "links", "items": [{"label": "Sign up as a supplier", "url": SITE + "/sell/"}]}, {"type": "verify"}]

    def _do_jobs(self, chat):
        jobs = self._open_jobs(chat)
        if not self._supplier_of(chat):
            return self._do_supplier(chat)
        if not jobs:
            return "No job is open for your trust level right now.", []
        real = jobs.filtered(lambda j: not j.is_sample) or jobs
        rows = [[j.name + (" (practice)" if j.is_sample else ""), "%s, %g %s%s" % (
            j.title, j.quantity, j.uom or "pcs", ", needed by %s" % j.needed_by if j.needed_by else "")] for j in real[:10]]
        return "These jobs are open to you.", [{"type": "list", "rows": rows}, {"type": "buttons", "items": [
            {"label": "Send my price", "form": "supplier_quote"}, {"label": "Ask about a job", "form": "supplier_question"}]}]

    def _do_shop_orders(self, chat):
        orders = self._shop_orders(chat)
        if not orders:
            return "You have no confirmed order from us yet.", []
        views = [po.os_shop_view() for po in orders[:10]]
        return "These are your orders from us.", [
            {"type": "list", "rows": [[v["order"], v["status"], v["your_next_step"] or ""] for v in views]},
            {"type": "links", "items": [{"label": "Open %s" % v["order"], "url": v["page"]} for v in views[:6]]},
            {"type": "buttons", "items": [{"label": "Send an update", "form": "shop_update"}]}]

    def _do_stuck(self, chat):
        if not chat._is_staff():
            raise UserError("That is not available here.")
        rows = self._stuck()
        return ("These orders wait for us or a shop." if rows else "No order is waiting for us or a shop."), (
            [{"type": "list", "rows": [[r["order"], r["step"], "next: %s" % r["next"]] for r in rows]}] if rows else [])

    @api.model
    def _stuck(self):
        """Runs as the person in Floor: only orders they may open."""
        if not self.env["sale.order"].has_access("read"):
            return []
        rows = []
        for so in self.env["sale.order"].search([("state", "in", ("draft", "sale"))], order="create_date", limit=200):
            path = so.os_path()
            if path["next_by"] in ("us", "shop") and path["key"] != "closed":
                rows.append({"order": so.name, "buyer": so.partner_id.display_name, "step": "%d. %s" % (path["number"], path["label"]),
                             "next": path["next"], "waits_for": path["next_by"], "problem": path["problem"]})
        return rows[:25]

    # ------------------------------------------------------------ look-ups for the AI
    @api.model
    def _tools(self, chat):
        tools = super()._tools(chat)
        if chat._is_staff():
            tools["order_path"] = ("Where one buyer order is on the 12 steps, with its shop orders and their updates.",
                                   {"order": {"type": "string", "description": "e.g. S00012"}}, ["order"])
            tools["stuck_orders"] = ("Buyer orders that wait for us or for a shop, oldest first.", {}, [])
            return tools
        tools.update({
            "find_catalogue_part": ("Search standard parts we sell now, with price before GST, stock and dispatch days.",
                                    {"text": {"type": "string", "description": "Name, part number or HSN code"}}, ["text"]),
            "rough_estimate": ("A rough price range for a part made to drawing, from our own rate card. Needs process, material, finished "
                               "weight of one part in kg, and quantity. Ask for what is missing; never assume a weight.",
                               {"process": {"type": "string"}, "material": {"type": "string"},
                                "weight_kg": {"type": "number"}, "quantity": {"type": "number"}},
                               ["process", "material", "weight_kg", "quantity"]),
            "my_orders": ("This person's quotes, orders and enquiries, each with its step.", {}, []),
            "track_order": ("One of this person's orders: step, problem, next step, shipment, documents, amount to pay.",
                            {"order": {"type": "string", "description": "Order number or their own PO number"}}, ["order"]),
            "open_jobs": ("Jobs open for suppliers to quote, with process, material, quantity and dates.", {}, []),
        })
        if self._supplier_of(chat):
            tools["my_shop_orders"] = ("This supplier's quotes to us and orders from us: status, next step, payment.", {}, [])
        return tools

    def _look_find_catalogue_part(self, turn, text=""):
        text = str(text).strip()[:60]
        Product = self.env["product.template"].sudo()
        base = [("sale_ok", "=", True), ("is_published", "=", True), ("list_price", ">", 0)]
        found = Product.search(base + ["|", ("name", "ilike", text), ("default_code", "ilike", text)], limit=6) if text else Product
        if not found:  # words in another order, e.g. "2RS 6204 bearing"
            want = words(text)
            found = Product.search(base, limit=2000).filtered(
                lambda p: want and want <= words("%s %s" % (p.name, p.default_code or "")))[:6]
        items = []
        for p in found:
            live = p.os_listing_ids.filtered(lambda i: i.state == "live")
            items.append({"name": p.name, "part_number": p.default_code or None, "price_each_before_gst": round(p.list_price, 2),
                          "currency": p.currency_id.name, "in_stock": p.os_seller_stock if live else "on order",
                          "ships_in_days": p.os_seller_lead_days if live else None})
        if found:
            turn.cards.append({"type": "links", "items": [
                {"label": "%s: %s %s" % (p.name, p.currency_id.name, "{:,.2f}".format(p.list_price)),
                 "url": p.get_base_url() + p.website_url} for p in found[:5]]})
        return {"found": items} if items else {
            "found": [], "tell_them": "We don't list it yet. We can still source it: offer the enquiry form."}

    def _look_rough_estimate(self, turn, process="", material="", weight_kg=0, quantity=0):
        weight, qty = float(weight_kg or 0), float(quantity or 0)
        if weight <= 0 or qty <= 0:
            return {"estimate": None, "ask": "Ask for the finished weight of one part in kg and the quantity."}
        best = None
        for rate in self.env["akbar.rate"].sudo().search([("company_id", "in", (False, self.env.company.id))]):
            # every word of the rate must be in what they said, so EN8 is never priced as EN24
            need_p, need_m = words(rate.process), words(rate.material)
            if need_p <= words(process) and need_m <= words(material) and weight <= rate.max_kg:
                score = len(need_p) + len(need_m)
                if not best or score > best[0]:
                    best = (score, rate)
        if not best:
            return {"estimate": None, "tell_them": "We have no rate on file for this, so our engineers price it. Offer the enquiry form."}
        rate = best[1]
        low, high = rate._estimate(weight, qty)
        cur = rate.currency_id.name
        turn.log.append({"tool": "rate card", "rate": rate.id, "weight_kg": weight, "quantity": qty})
        turn.cards.append({"type": "list", "rows": [
            ["Rough estimate", "%s %s to %s" % (cur, "{:,.0f}".format(low), "{:,.0f}".format(high))],
            ["For", "%g parts, %s, %s, %g kg each" % (qty, rate.process, rate.material, weight)],
            ["Not included", "GST, freight, special finish or testing"],
            ["Please note", "This is not a quote. An engineer checks the drawing before you get a price."]]})
        return {"low": low, "high": high, "currency": cur, "for": "the whole order, before GST and freight",
                "must_say": "This is a rough estimate, not a quote. An engineer checks the drawing first."}

    def _need_check(self, turn):
        turn.cards.append({"type": "verify"})
        return {"need": "Their email must be checked first. A box to do that is now shown under your answer; tell them to use it."}

    def _look_my_orders(self, turn):
        chat = turn.chat
        if not chat.partner_id and not chat.email:
            return self._need_check(turn)
        orders = self._orders(chat)[:10]
        if orders:
            turn.cards.append({"type": "buttons", "items": [{"label": "Open %s" % so.name, "do": "order:%d" % so.id} for so in orders[:6]]})
        return {"orders": [{"order": so.name, "their_reference": so.client_order_ref or None, "step": so.os_step,
                            "problem": so.os_path()["problem"]} for so in orders],
                "enquiries_with_our_team": [{"about": lead.name, "since": fields.Date.to_string(lead.create_date.date())}
                                            for lead in self._enquiries(chat)]}

    def _look_track_order(self, turn, order=""):
        chat = turn.chat
        if not chat.partner_id and not chat.email:
            return self._need_check(turn)
        so = self._pick(self._orders(chat), order, "client_order_ref")
        if not so:
            return {"error": "No such order for this person.", "their_orders": self._orders(chat)[:10].mapped("name")}
        view = so.os_buyer_view()
        turn.cards += self._order_cards(view)
        return {k: v for k, v in view.items() if k not in ("steps", "documents", "page")} | {
            "documents": [d["label"] for d in view["documents"]]}

    def _look_open_jobs(self, turn):
        chat = turn.chat
        supplier = self._supplier_of(chat)
        if supplier:
            jobs = self._open_jobs(chat)
        else:  # the same public board anyone can open: no drawings, no buyers
            jobs = self.env["os.supplier.job"].sudo().search([("state", "=", "open")], limit=20)
        real = jobs.filtered(lambda j: not j.is_sample)
        mine = {q.job_id.id: q for q in supplier.os_quote_ids} if supplier else {}
        return {"jobs": [{
            "job": j.name, "part": j.title, "process": j.process or None, "material": j.material or None, "tolerance": j.tolerance or None,
            "finish": j.finish or None, "quantity": j.quantity, "needed_by": j.needed_by and fields.Date.to_string(j.needed_by),
            "quotes_close": j.quote_by and fields.Date.to_string(j.quote_by), "drawing": "on the job page" if j.drawing and supplier else None,
            "you_quoted": bool(mine.get(j.id))} for j in real[:15]],
            "to_quote": None if supplier else "They need a free supplier login: %s/sell/" % SITE}

    def _look_my_shop_orders(self, turn):
        chat = turn.chat
        quotes = self._supplier_of(chat).os_quote_ids.filtered(lambda q: not q.is_sample).sorted("id", reverse=True)[:10]
        views = [po.os_shop_view() for po in self._shop_orders(chat)[:10]]
        if views:
            turn.cards.append({"type": "links", "items": [{"label": "Open %s" % v["order"], "url": v["page"]} for v in views[:6]]})
        return {"quotes": [{"job": q.job_id.name, "part": q.job_id.title, "price_each": q.unit_price, "days": q.lead_days,
                            "result": dict(q._fields["state"].selection)[q.state]} for q in quotes],
                "orders": [{k: v for k, v in view.items() if k != "page"} for view in views]}

    def _look_order_path(self, turn, order=""):
        so = self.env["sale.order"].search([("name", "=ilike", (order or "").strip().replace("%", "").replace("_", ""))], limit=1)
        if not so:
            return {"error": "No order with that number that this login can open."}
        path = so.os_path()
        turn.cards.append({"type": "steps", "title": so.name, "steps": path["steps"]})
        turn.cards.append({"type": "links", "items": [{"label": "Open %s" % so.name, "url": "%s/odoo/sale.order/%s" % (so.get_base_url(), so.id)}]})
        out = {"order": so.name, "buyer": so.partner_id.display_name, "step": "%d. %s" % (path["number"], path["label"]),
               "next": path["next"], "waits_for": path["next_by"], "problem": path["problem"]}
        if self.env["purchase.order"].has_access("read"):
            shops = so.os_shop_orders().with_user(self.env.user).filtered(lambda p: p.has_access("read"))
            out["shop_orders"] = [dict(po.os_shop_view(), shop=po.partner_id.display_name, notes=[
                u.note for u in po.sudo().os_update_ids if u.note]) for po in shops]
        return out

    def _look_stuck_orders(self, turn):
        return {"orders": self._stuck()}

    # ------------------------------------------------------------ forms
    @api.model
    def _forms(self, chat):
        forms = super()._forms(chat)
        if chat._is_staff():
            return forms
        who = [] if chat.partner_id else [
            ("name", "Your name", "text", True), ("company", "Company", "text", True),
            ("email", "Work email", "email", not chat.email), ("phone", "Phone", "phone", False)]
        forms["enquiry"] = {
            "title": "Your requirement", "button": "Send to OrderShed", "files": True,
            "what": "Send a new requirement (custom or standard parts) to be priced.",
            "fields": [
                ("need", "What do you need?", "long", True), ("quantity", "Quantity", "text", True),
                ("material", "Material", "text", False), ("process", "Process, if you know it", "text", False),
                ("needed_by", "Needed by", "date", False), ("deliver_to", "Deliver to (city, country)", "text", False),
                ("reference", "Your reference", "text", False),
                ("nda", "Handle my files under NDA", [("no", "Not needed"), ("yes", "Yes")], False)] + who}
        orders = self._orders(chat)
        if orders:
            forms["order_note"] = {
                "title": "About your order", "button": "Send to the team", "what": "Ask, change, report a problem, or say the parts arrived, on one of their orders.",
                "fields": [("order", "Order", [(str(o.id), o.name) for o in orders], True), ("about", "What is it about?", ABOUT, True),
                           ("message", "Message", "long", True)]}
        jobs = self._open_jobs(chat)
        if jobs:
            pick = [(str(j.id), "%s: %s%s" % (j.name, j.title, " (practice)" if j.is_sample else "")) for j in jobs[:40]]
            forms["supplier_quote"] = {
                "title": "Your price", "button": "Send my price", "what": "Send or change this supplier's price on an open job.",
                "fields": [("job", "Job", pick, True), ("unit_price", "Price per piece (%s), without GST" % self.env.company.sudo().currency_id.name, "number", True),
                           ("lead_days", "Days to dispatch", "number", True), ("note", "Note", "long", False)]}
            forms["supplier_question"] = {
                "title": "Ask about a job", "button": "Send my question", "what": "Ask our team a question about an open job.",
                "fields": [("job", "Job", pick, True), ("question", "Your question", "long", True)]}
        shop = self._shop_orders(chat)
        if shop:
            forms["shop_update"] = {
                "title": "Update on an order", "button": "Send update", "what": "Tell us how a shop order is going: material, started, finished, testing, sent, or a delay.",
                "fields": [("order", "Order", [(str(p.id), p.name) for p in shop], True),
                           ("step", "What happened?", [(k, lab) for k, lab, _s in SHOP_STEPS], True),
                           ("expected", "New expected date, if it changed", "date", False),
                           ("note", "Note (transporter and LR number if sent)", "long", False)]}
        return forms

    # ------------------------------------------------------------ what Confirm does
    def _todo(self, record, summary, note, user=None):
        record.sudo().activity_schedule("mail.mail_activity_data_todo", summary=summary, note=note,
                                        user_id=(user or self.env.ref("base.user_admin")).id)

    def _run_enquiry(self, chat, v):
        labels = [("quantity", "Quantity"), ("material", "Material"), ("process", "Process"), ("needed_by", "Needed by"),
                  ("deliver_to", "Deliver to"), ("reference", "Their reference")]
        lines = ["%s: %s" % (lab, v[k]) for k, lab in labels if v.get(k)]
        if v.get("nda") == "yes":
            lines.append("Asked for files to be handled under the mutual NDA.")
        text = "\n".join([v["need"], ""] + lines)
        files = chat._files().filtered(lambda f: not f.description)
        if chat.partner_id and self._is_buyer(chat):
            record = self.env["sale.order"].sudo().create({
                "partner_id": chat.partner_id.id, "client_order_ref": v.get("reference") or False,
                "commitment_date": v.get("needed_by") or False, "os_from_portal": True, "os_requirement": text})
            record.message_post(body="New requirement through Decibyl, chat %s." % chat.id, subtype_xmlid="mail.mt_note")
            self._todo(record, "Quote this requirement", "Read it (AI can help), price it, send the quote.", record.user_id)
            number = record.name
        else:
            Tag = self.env["crm.tag"].sudo()
            tag = Tag.search([("name", "=", "Decibyl chat")], limit=1) or Tag.create({"name": "Decibyl chat"})
            company = v.get("company") or chat.partner_id.commercial_partner_id.name
            person = v.get("name") or chat.partner_id.name
            record = self.env["crm.lead"].sudo().create({
                "name": "Quote request: %s" % (company or person), "type": "opportunity", "contact_name": person,
                "partner_name": company or False, "email_from": chat.email or v.get("email"), "phone": v.get("phone") or False,
                "description": Markup("<p>%s</p><p>Sent through Decibyl, chat %s, started on %s</p>") % (_html(text), chat.id, chat.page or "-"),
                "tag_ids": [(6, 0, tag.ids)], "user_id": False})
            number = "R%05d" % record.id
        for f in files:  # a copy goes with the request; the chat keeps its own until it is deleted
            f.copy({"res_model": record._name, "res_id": record.id})
            f.description = "Sent with %s" % number
        to = chat.email or v.get("email")
        if to:
            self._mail(to, "We have your requirement (%s)" % number,
                       "<p>Hello %s,</p><p>Thank you. We have your requirement and an engineer will check it. This is what you sent:</p>"
                       "<p>%s</p><p>Files: %s</p><p>To add something, reply to this email. To see where it is, open the chat on "
                       "ordershed.com and choose \"Track my order\".</p>" % (
                           escape(v.get("name") or chat.partner_id.name or ""), _html(text), escape(", ".join(files.mapped("name")) or "none")))
        if self._team_email():
            self._mail(self._team_email(), "New requirement %s: %s" % (number, v.get("company") or chat.partner_id.commercial_partner_id.name or v.get("name")),
                       "<p>%s</p><p><a href=\"%s/odoo/%s/%s\">Open it in Floor</a></p>" % (
                           _html(text), record.get_base_url(), record._name, record.id), reply_to=to)
        missing = [lab for k, lab in (("material", "material"), ("needed_by", "the date you need it")) if not v.get(k)]
        if not files:
            missing.insert(0, "a drawing or list")
        return "Sent. Your request number is %s. An engineer checks it, then you get one price.%s" % (
            number, " It helps to add %s: just reply to our email." % ", ".join(missing) if missing else ""), [
                {"type": "buttons", "items": self._menu(chat)}]

    def _run_order_note(self, chat, v):
        order = self._orders(chat).filtered(lambda o: str(o.id) == v["order"])
        if not order:
            raise UserError("That order is not available here.")
        about = dict(ABOUT)[v["about"]]
        order.message_post(body=Markup("<b>%s</b><br/>%s") % (about, _html(v["message"])), author_id=chat.partner_id.id,
                           message_type="comment", subtype_xmlid="mail.mt_note")
        step = {"arrived": "delivered", "problem": "problem_buyer"}.get(v["about"])
        if step == "delivered" and "shipped" not in order._os_evidence()[0]:
            raise UserError("%s is not marked as shipped yet. Please tell us what you received with \"A question\"." % order.name)
        if step:
            self.env["os.order.update"].sudo().create({"sale_id": order.id, "step": step, "note": v["message"], "by_id": chat.partner_id.id})
        if v["about"] != "arrived":
            self._todo(order, "Buyer wrote: %s" % about.lower(), _html(v["message"]), order.user_id)
        if v["about"] == "problem":
            chat._flag("Buyer reported a problem on %s" % order.name)
            if self._team_email():
                self._mail(self._team_email(), "Problem reported on %s" % order.name, "<p>%s</p><p><a href=\"%s/odoo/sale.order/%s\">Open it in Floor</a></p>" % (
                    _html(v["message"]), order.get_base_url(), order.id), reply_to=chat.email)
        return {"arrived": "Thank you. %s is marked as delivered." % order.name,
                "problem": "I'm sorry about that. The team has your report on %s and will write to you. Photos help: attach them here or reply to our email." % order.name,
                }.get(v["about"], "Sent. The team has your message on %s." % order.name), []

    def _job(self, chat, job_id):
        job = self._open_jobs(chat).filtered(lambda j: str(j.id) == job_id)
        if not job:
            raise UserError("That job is no longer open.")
        return job

    def _run_supplier_quote(self, chat, v):
        job, supplier = self._job(chat, v["job"]), self._supplier_of(chat)
        days = int(float(v["lead_days"]))
        if days < 1:
            raise UserError("Please give at least one day to dispatch.")
        quote = supplier.os_quote_ids.filtered(lambda q: q.job_id == job)[:1]
        vals = {"unit_price": float(v["unit_price"]), "lead_days": days, "note": v.get("note") or False}
        if quote:
            if quote.state != "sent":
                raise UserError("This quote was already decided.")
            quote.sudo().write(vals)
        else:
            self.env["os.supplier.quote"].sudo().create(dict(vals, job_id=job.id, supplier_id=supplier.id))
        if not job.is_sample:
            job.sudo().message_post(body="%s from %s through Decibyl: %s per unit, %s days." % (
                "Changed quote" if quote else "New quote", supplier.name, v["unit_price"], days))
        if job.is_sample:
            return "Saved. This is a practice job, so it will not become an order. Real jobs work the same way.", []
        return "Your price for %s is with our team. We'll tell you if it is chosen." % job.name, []

    def _run_supplier_question(self, chat, v):
        job = self._job(chat, v["job"])
        user = chat.user_id or chat.partner_id.sudo().user_ids.filtered("active")[:1]
        # job.ask wants a login for the reply address; without one the answer goes to the company's email
        job.sudo().ask(self._supplier_of(chat), user or self.env["res.users"], v["question"])
        return "Sent. The answer comes to your email and shows on the job page.", []

    def _run_shop_update(self, chat, v):
        order = self._shop_orders(chat).filtered(lambda p: str(p.id) == v["order"])
        if not order:
            raise UserError("That order is not available here.")
        label = {k: lab for k, lab, _s in SHOP_STEPS}[v["step"]]
        self.env["os.order.update"].sudo().create({
            "purchase_id": order.id, "step": v["step"], "note": v.get("note") or False, "expected": v.get("expected") or False,
            "by_id": chat.partner_id.id})
        extra = "".join(["<br/>New expected date: %s" % v["expected"] if v.get("expected") else "",
                         "<br/>%s" % _html(v["note"]) if v.get("note") else ""])
        order.message_post(body=Markup("<b>Shop update: %s</b>") % label + Markup(extra), author_id=chat.partner_id.id,
                           message_type="comment", subtype_xmlid="mail.mt_note")
        if v["step"] == "problem" or v.get("expected"):
            self._todo(order, "Shop reports a problem or new date", Markup(extra), order.user_id)
            for so in self._buyer_orders(order):
                self._todo(so, "Shop reports a problem or new date: check the buyer's date", "%s: %s" % (order.name, label), so.user_id)
        return "Thank you. %s is updated: %s." % (order.name, label[0].lower() + label[1:]), []

    @api.model
    def _buyer_orders(self, po):
        """The buyer orders behind a shop order. For our team only."""
        SO = self.env["sale.order"].sudo()
        jobs = self.env["os.supplier.job"].sudo().search([("purchase_id", "=", po.id)])
        near = SO.search([("name", "in", [t for t in (po.origin or "").replace(",", " ").split()])])
        return jobs.sale_id | near
