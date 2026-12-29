# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""What should be done right now, worked out from Floor's own records. No AI here: the same records always give the same answer.

Each `_wanted_<agent>()` returns {key: function that prepares the draft}. The key holds what the work is about and since when,
so the same thing is prepared once, and again only after something new happened.
"""
from datetime import datetime, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

CHASES = ("chase_accept", "chase_late", "chase_files", "chase_update")


def day(value):
    return value.strftime("%d %b %Y") if value else ""


def few(items, n=3):
    items = list(items)
    return ", ".join(items[:n]) + (" and %d more" % (len(items) - n) if len(items) > n else "")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    os_sent_on = fields.Datetime(copy=False, readonly=True)

    def write(self, vals):
        if vals.get("state") == "sent":
            vals = dict(vals, os_sent_on=fields.Datetime.now())
        return super().write(vals)


class SupplierJob(models.Model):
    _inherit = "os.supplier.job"

    os_shown_on = fields.Datetime(copy=False, readonly=True)
    os_opened_on = fields.Datetime(copy=False, readonly=True)

    def write(self, vals):
        now = fields.Datetime.now()
        if vals.get("os_shown"):
            vals = dict(vals, os_shown_on=now)
        if vals.get("state") == "open":
            vals = dict(vals, os_opened_on=now)
        return super().write(vals)

    def _crew_asked(self):
        """The shops we asked for a price: the ones a person approved, or, when the job was opened by hand, every shop it fits."""
        self.ensure_one()
        asked = self.env["os.work"].sudo().search([("kind", "=", "ask_prices"), ("job_id", "=", self.id), ("state", "=", "done")]).shop_ids
        return asked or self._fits()


class Work(models.Model):
    _inherit = "os.work"

    # ------------------------------------------------------------ requests
    @api.model
    def _wanted_request(self):
        since = fields.Datetime.now() - timedelta(days=60)
        wanted = {}
        for so in self.env["sale.order"].sudo().search([("state", "=", "draft"), ("os_from_portal", "=", True), ("create_date", ">", since)], order="id"):
            read = self.search([("key", "=", "lines:%d" % so.id)])
            if not so.order_line and not so.os_job_ids:
                wanted["lines:%d" % so.id] = lambda so=so: self._make_lines(so)
            missing = read.line_ids.filtered("question")
            if missing and read.state in ("waiting", "done") and so.partner_id.email:
                wanted["question:%d" % so.id] = lambda so=so, missing=missing: self._make_question(so, missing)
        return wanted

    def _make_lines(self, so):
        lines, by, notes = self._read_request(so)
        missing = len([l for l in lines if l["question"]])
        why = ["%s sent this%s." % (so.partner_id.commercial_partner_id.name, ", needed by %s" % day(so.commitment_date) if so.commitment_date else "")]
        why.append("%d line%s read%s." % (len(lines), "" if len(lines) == 1 else "s", ", %d with something missing" % missing if missing else "") if lines
                   else "I could not find any lines. Please add them from the request.")
        if by == "ai":
            why.append("The AI model read this. Compare every line with the file.")
        return {"kind": "lines", "title": "%s: %s" % (so.name, few((l["name"].split(",")[0] for l in lines), 2) or "new request"), "why": "\n".join(why + notes), "sale_id": so.id,
                "partner_id": so.partner_id.id, "read_by": by, "line_ids": [(0, 0, l) for l in lines]}

    def _make_question(self, so, missing):
        rows = "\n".join("- %s: %s" % (l.name, l.question) for l in missing[:15])
        return {"kind": "question", "title": "%s: %d thing%s missing" % (so.name, len(missing), "" if len(missing) == 1 else "s"), "sale_id": so.id, "partner_id": so.partner_id.id,
                "why": "A price needs these. Without them shops guess, and the price goes up.", "subject": "%s: one question before we price it" % so.name,
                "body": "Thank you for your request %s%s. To price it we still need:\n\n%s\n\nReply to this email, and attach the drawing if one is missing." % (
                    so.name, " (%s)" % so.client_order_ref if so.client_order_ref else "", rows), "path": "/my/orders/%d" % so.id, "link_text": "Open your request"}

    # ------------------------------------------------------------ prices
    @api.model
    def _wanted_price(self):
        now, wanted = fields.Datetime.now(), {}
        for job in self.env["os.supplier.job"].sudo().search([("state", "in", ("draft", "open")), ("is_sample", "=", False)], order="id"):
            if job.state == "draft":
                if job.sale_id and job.sale_id.state in ("draft", "sent"):
                    wanted["ask:%d" % job.id] = lambda job=job: self._make_ask(job)
                continue
            quotes = job.quote_ids.filtered(lambda q: q.state == "sent")
            asked, opened = job._crew_asked(), job.os_opened_on or job.write_date
            quiet = asked - quotes.supplier_id
            n, last = self._tried("remind_price", "job_id", job, opened)
            enough = quotes and (not quiet or len(quotes) >= 3 or opened <= now - timedelta(days=3))
            if enough and not job.os_shown and job.sale_id.state in ("draft", "sent"):
                wanted["show:%d" % job.id] = lambda job=job, quotes=quotes, quiet=quiet: self._make_show(job, quotes, quiet)
            elif quiet and not job.os_shown and n < 2 and (last or opened) <= now - timedelta(days=2) and not (job.quote_by and job.quote_by < now.date()):
                wanted["remind:%d:%d" % (job.id, n)] = lambda job=job, quiet=quiet, n=n: self._make_remind(job, quiet, n)
            elif asked and not quotes and n >= 2 and last <= now - timedelta(days=1):
                wanted["noquote:%d" % job.id] = lambda job=job, asked=asked: {
                    "kind": "call_shop", "urgent": True, "title": "No price yet for %s" % job.title, "job_id": job.id, "sale_id": job.sale_id.id, "shop_ids": [(6, 0, asked.ids)],
                    "why": "Asked once and reminded twice since %s, no shop has quoted. Call them, or ask other shops.\n%s" % (day(opened), self._numbers(asked))}
        return wanted

    @api.model
    def _numbers(self, shops):
        return "\n".join("%s: %s" % (s.name, s.phone or s.child_ids.filtered("phone")[:1].phone or "no phone number") for s in shops[:8])

    @api.model
    def _best_shops(self, job, limit=5):
        """Verified, not paused, with the job's process; best delivery record first."""
        shops = self.env["res.partner"].sudo().search([("os_supplier_type", "!=", False), ("parent_id", "=", False), ("os_trust", "in", ("verified", "trusted")), ("os_paused", "=", False),
                                                       ("os_process_ids", "in", job.process_id.ids)]) if job.process_id else self.env["res.partner"]
        shops = shops.filtered(lambda s: s.email and s.os_trust_rank() >= {"new": 0}.get(job.min_trust, 1))
        words = {w for w in (job.material or "").lower().split() if len(w) > 1}
        return shops.sorted(lambda s: (-s._os_record()["score"], -len(words & set((s.os_materials or "").lower().replace(",", " ").split())), s.id))[:limit]

    def _make_ask(self, job):
        shops = self._best_shops(job)
        why = "Matched on %s%s, best delivery record first: %s." % (job.process_id.name, " and %s" % job.material if job.material else "", few(shops.mapped("name"), 5)) if shops else (
            "Set the process on the job first, or choose the shops here." if not job.process_id else "No verified shop has %s yet. Choose shops here, or verify a new one." % job.process_id.name)
        if not job.drawing:
            why += "\nThere is no drawing on the job yet."
        facts = [("Quantity", "%g %s" % (job.quantity, job.uom or "nos")), ("Material", job.material), ("Tolerance", job.tolerance), ("Finish", job.finish), ("Needed by", day(job.needed_by))]
        return {"kind": "ask_prices", "title": "%s, %g %s" % (job.title, job.quantity, job.uom or "nos"), "why": why, "job_id": job.id, "sale_id": job.sale_id.id, "shop_ids": [(6, 0, shops.ids)],
                "subject": "New job: %s" % job.title, "path": "/my/jobs/%d" % job.id, "link_text": "See the job and send your price",
                "body": "We have a job that fits your shop: %s.\n\n%s\n\nPlease send your price per piece and your days to dispatch. If something is unclear, ask on the job page. If it does not fit, just skip it." % (
                    job.title, "\n".join("%s: %s" % f for f in facts if f[1]))}

    def _make_remind(self, job, quiet, n):
        return {"kind": "remind_price", "title": "%s: %d shop%s not answered" % (job.title, len(quiet), "" if len(quiet) == 1 else "s"), "job_id": job.id, "sale_id": job.sale_id.id,
                "shop_ids": [(6, 0, quiet.ids)], "why": "%s. Quotes so far: %d." % ("Asked 2 days ago" if not n else "Reminded once already", len(job.quote_ids.filtered(lambda q: q.state == "sent"))),
                "subject": "Your price for %s" % job.title, "path": "/my/jobs/%d" % job.id, "link_text": "Send your price",
                "body": "We are still waiting for your price for %s, %g %s%s.\n\nCan you quote it? If it does not fit your shop, no reply is needed." % (
                    job.title, job.quantity, job.uom or "nos", ", needed by %s" % day(job.needed_by) if job.needed_by else "")}

    def _make_show(self, job, quotes, quiet):
        cur = job.currency_id
        best = next((o for o in job._os_offers() if o["best"]), None) or (job._os_offers() or [None])[0]
        rows = ["%s: %s per piece, %d days" % (q.supplier_id.name, cur.format(q.unit_price), q.lead_days) for q in quotes.sorted("unit_price")]
        return {"kind": "show_offers", "title": "%s: %d price%s in" % (job.title, len(quotes), "" if len(quotes) == 1 else "s"), "job_id": job.id, "sale_id": job.sale_id.id,
                "why": "%s\n\nBest fit: %s%s.%s\nThe buyer sees prices with our %g%% on top and no shop names." % (
                    "\n".join(rows), best["quote"].supplier_id.name if best else "-", ", %s" % best["why"].lower() if best and best["why"] else "",
                    "\nStill waiting for %s." % few(quiet.mapped("name")) if quiet else "", job.markup_percent)}

    def _do_ask_prices(self):
        job = self.job_id
        shops = self.shop_ids.filtered(lambda s: s.os_trust in ("verified", "trusted") and not s.os_paused)
        if not shops:
            raise UserError("Choose at least one verified shop that takes new jobs.")
        self.shop_ids = shops
        job.with_context(os_crew=True).action_open()
        result = self._mail(shops)
        self._log(job, result)
        return result

    def _do_remind_price(self):
        shops = self.shop_ids - self.job_id.quote_ids.supplier_id  # someone may have quoted since the draft
        result = self._mail(shops)
        self._log(self.job_id, result)
        return result

    def _do_show_offers(self):
        self.job_id.action_os_show()
        return "Offers shown to %s" % self.sale_id.partner_id.commercial_partner_id.name

    # ------------------------------------------------------------ orders at the shops
    @api.model
    def _wanted_chase(self):
        now, wanted = fields.Datetime.now(), {}
        today = fields.Date.context_today(self)
        for po in self.env["purchase.order"].sudo().search([("state", "=", "purchase"), ("os_answer", "in", ("waiting", "accepted"))], order="id"):
            shop = po.partner_id.commercial_partner_id
            if po.receipt_status == "full" or not any(l._os_to_ship() > 0 for l in po.order_line.filtered(lambda l: not l.display_type)):
                continue
            theirs = po.os_update_ids.filtered(lambda u: u.by_id.commercial_partner_id == shop)
            if "sent" in theirs.mapped("step"):
                continue
            sign = max([d for d in [po.os_answered_on or po.date_approve or po.create_date] + theirs.mapped("create_date") + po.os_file_ids.mapped("create_date") if d])
            tries = [self._tried(k, "purchase_id", po, sign) for k in CHASES]
            n, last = sum(t[0] for t in tries), max([t[1] for t in tries if t[1]], default=None)
            calls, called = self._tried("call_shop", "purchase_id", po, sign)
            stamp = "%d:%s:%d" % (po.id, sign.strftime("%y%m%d%H%M%S"), n)
            kind = None
            if po.os_answer == "waiting":
                kind, n_days = "chase_accept", 1
            else:
                missing, promised = po._os_missing_files(), po.os_promised
                lead = (promised - (po.os_answered_on or sign).date()).days if promised else 9
                n_days = 1
                if promised and promised < today:
                    kind, n_days = "chase_late", 0
                elif missing and promised and promised <= today + timedelta(days=3):
                    kind, n_days = "chase_files", 0
                else:
                    kind, n_days = "chase_update", min(max(lead // 3, 2), 5)
            if n >= 2:
                if last <= now - timedelta(days=2) and (not called or called <= now - timedelta(days=3)):
                    wanted["call:%s:%d" % (stamp, calls)] = lambda po=po, shop=shop, n=n, kind=kind: self._make_call(po, shop, n, kind)
            elif (last or sign) <= now - timedelta(days=2 if last else n_days):
                wanted["%s:%s" % (kind, stamp)] = lambda po=po, shop=shop, kind=kind, sign=sign, n=n: self._make_chase(po, shop, kind, sign, n)
        return wanted

    def _make_chase(self, po, shop, kind, sign, n):
        part = few(po.order_line.filtered(lambda l: not l.display_type).mapped("name"), 2)
        files = " and ".join(m.lower() for m in po._os_missing_files())
        title, why, body, link = {
            "chase_accept": ("not accepted yet", "Sent to the shop on %s." % day(po.date_approve or po.create_date),
                             "Order %s (%s) is waiting for your answer.\n\nPlease accept it with the date you can send the parts, or tell us if you can't take it." % (po.name, part), "Accept or decline"),
            "chase_late": ("past its date", "The shop promised %s. Last sign from them: %s." % (day(po.os_promised), day(sign)),
                           "Order %s (%s) was promised for %s and has not been sent yet.\n\nWhen will it leave? Please send the new date and the reason, so we can plan around it." % (po.name, part, day(po.os_promised)), "Send the new date"),
            "chase_files": ("%s missing" % files, "The parts are due to leave on %s and can't ship without %s." % (day(po.os_promised), files),
                            "Order %s (%s) is due to leave on %s.\n\nWe still need the %s. The shipment can't be created before it is uploaded. A clear photo is fine." % (po.name, part, day(po.os_promised), files), "Upload the files"),
            "chase_update": ("no news since %s" % sign.strftime("%d %b"), "Promised for %s." % day(po.os_promised),
                             "How is order %s (%s) going?\n\nPlease tap the stage it is at. It takes a few seconds. If the date moves, tell us the new one now." % (po.name, part), "Send an update"),
        }[kind]
        return {"kind": kind, "title": "%s, %s: %s" % (po.name, shop.name, title), "why": why + ("\nThis is the second reminder." if n else ""), "urgent": kind == "chase_late", "purchase_id": po.id,
                "sale_id": po._os_for_buyers()[:1].id, "partner_id": shop.id, "subject": "Order %s: %s" % (po.name, {
                    "chase_accept": "please accept or decline", "chase_late": "new date needed", "chase_files": "%s needed" % files, "chase_update": "how is it going?"}[kind]),
                "body": body, "path": "/my/supply/%d" % po.id, "link_text": link}

    def _make_call(self, po, shop, n, kind):
        return {"kind": "call_shop", "urgent": True, "title": "Call %s about %s" % (shop.name, po.name), "purchase_id": po.id, "sale_id": po._os_for_buyers()[:1].id, "partner_id": shop.id,
                "why": "%d emails, no answer. %s\n%s" % (n, "They have not accepted the order." if kind == "chase_accept" else "Promised for %s." % day(po.os_promised), self._numbers(shop))}

    # ------------------------------------------------------------ buyers
    @api.model
    def _wanted_buyer(self):
        now, wanted = fields.Datetime.now(), {}
        today = fields.Date.context_today(self)
        for po in self.env["purchase.order"].sudo().search([("state", "=", "purchase"), ("os_answer", "=", "accepted"), ("os_promised", "!=", False)], order="id"):
            if po.receipt_status == "full" or po.os_promised < today:
                continue
            for so in po._os_for_buyers().filtered(lambda s: s.state == "sale" and s.partner_id.email):
                want = fields.Date.to_date(so.commitment_date) or min((d for d in so.os_job_ids.filtered(lambda j: j.purchase_id == po).mapped("needed_by") if d), default=None)
                if want and po.os_promised > want:
                    wanted["late:%d:%d:%s" % (so.id, po.id, po.os_promised)] = lambda so=so, po=po, want=want: {
                        "kind": "tell_late", "urgent": True, "title": "%s: parts will be late" % so.name, "sale_id": so.id, "purchase_id": po.id, "partner_id": so.partner_id.id,
                        "why": "The buyer asked for %s. The shop now says %s, and we still inspect and ship after that." % (day(want), day(po.os_promised)), "subject": "%s: new date for your parts" % so.name,
                        "body": "Your order %s%s will not be ready by %s as you asked.\n\nMaking the parts will now finish around %s. After that we inspect them and ship them to you.\n\nIf the date is a problem, reply to this email and we will look at sending a part of the order first." % (
                            so.name, " (%s)" % so.client_order_ref if so.client_order_ref else "", day(want), day(po.os_promised)), "path": "/my/orders/%d" % so.id, "link_text": "Follow the order"}
        since = now - timedelta(days=60)
        for so in self.env["sale.order"].sudo().search([("state", "in", ("draft", "sent")), ("create_date", ">", since)], order="id"):
            if not so.partner_id.email or (so.validity_date and so.validity_date < today):
                continue
            shown = so.os_job_ids.filtered(lambda j: j.os_shown and j.state == "open")
            chosen = shown and all(j.os_chosen_id for j in shown)
            if so.state == "draft" and (not shown or chosen):
                continue
            pay = so.state == "sent" and chosen
            start = so.os_sent_on or so.date_order if so.state == "sent" else max(shown.mapped("os_shown_on") or [now], default=now, key=lambda d: d or datetime.min)
            kind = "pay_followup" if pay else "quote_followup"
            n, last = self._tried(kind, "sale_id", so, start)
            if n < 2 and start and (last or start) <= now - timedelta(days=1 if pay and not last else 3):
                wanted["%s:%d:%s:%d" % (kind, so.id, start.strftime("%y%m%d%H%M%S"), n)] = lambda so=so, pay=pay, start=start, n=n, kind=kind: self._make_followup(so, pay, start, n, kind)
        return wanted

    def _make_followup(self, so, pay, start, n, kind):
        ref = " (%s)" % so.client_order_ref if so.client_order_ref else ""
        total = so.currency_id.format(so.amount_total)
        offers = so.state == "draft"
        body = ("You chose your offer for %s%s. The total is %s.\n\nWork starts when the payment arrives. If something stops you, reply here and we will sort it out." % (so.name, ref, total)) if pay else (
            "Your offers for %s%s are ready to compare.\n\nIs anything missing for you to decide? A question about the price, the date or the material: just reply to this email." % (so.name, ref) if offers else
            "Your quote %s%s, %s, is waiting for you.\n\nDoes the price and date work for you? If something should change, reply to this email." % (so.name, ref, total))
        return {"kind": kind, "title": "%s, %s: %s" % (so.name, so.partner_id.commercial_partner_id.name, "not paid yet" if pay else "no answer yet"), "sale_id": so.id, "partner_id": so.partner_id.id,
                "why": "Waiting since %s.%s" % (day(start), " Reminded once already." if n else ""), "subject": "%s: %s" % (so.name, "payment to start your order" if pay else "your offers" if offers else "your quote"),
                "body": body, "path": "/my/offers/%d" % so.id if offers else "/my/orders/%d" % so.id, "link_text": "Compare offers" if offers else "Open the order" if pay else "Open the quote"}
