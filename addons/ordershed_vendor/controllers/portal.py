# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""The supplier app. Every page works only on the signed-in supplier's own records."""
import re

from werkzeug.exceptions import NotFound

from odoo import fields, http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import request
from odoo.tools.binary import BinaryBytes
from odoo.http.stream import content_disposition

from odoo.addons.ordershed_app.controllers.home import Home
from odoo.addons.ordershed_docs.controllers.portal import OrderDocumentsPortal
from odoo.addons.ordershed_seller.controllers.portal import SellerCatalogue
from odoo.addons.ordershed_supplier.controllers.main import SupplierPortal, _clip

from ..models.check import ABROAD, DOCS, SECTIONS, TERMS_VERSION, TYPES, gstin_ok
from ..models.order import FILES, STAGES

MAX_BYTES = 10 * 1024 * 1024
MAGIC = {".pdf": b"%PDF", ".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8"}
MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
KEYS = [k for k, _l, _h in SECTIONS]


def _file(upload):
    """(name, bytes) of an uploaded PDF or photo; the content has to be what the name says."""
    name = re.sub(r"[^\w.\- ()]+", "_", (getattr(upload, "filename", "") or "").replace("\\", "/").split("/")[-1])[-120:]
    data = upload.read(MAX_BYTES + 1) if name else b""
    ext = "." + name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if not data:
        raise UserError("Please choose a file.")
    if len(data) > MAX_BYTES:
        raise UserError("Each file can be up to 10 MB.")
    if ext not in MAGIC or not data.startswith(MAGIC[ext]):
        raise UserError("Please send a PDF, JPG or PNG.")
    return name, BinaryBytes(data)


def _date(value):
    try:
        return fields.Date.to_date(value) if value else None
    except ValueError as exc:
        raise UserError("That date does not look right.") from exc


def _num(value):
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        n = -1
    return n if 0 <= n < 1e8 else 0.0


def _count(value):
    """A stock number the person typed. Junk is refused: read as zero it would wipe the stock."""
    try:
        n = float(value)
    except (TypeError, ValueError):
        n = -1
    if not 0 <= n < 1e8:
        raise UserError("Please type the number of pieces.")
    return n


def _give(record, name):
    ext = "." + name.lower().rsplit(".", 1)[-1]
    return request.make_response(record.file.content, headers=[
        ("Content-Type", MIME.get(ext, "application/octet-stream")), ("X-Content-Type-Options", "nosniff"),
        ("Content-Disposition", content_disposition(name, disposition_type="inline" if ext in MIME else "attachment"))])


class VendorHome(Home):

    @http.route()
    def home(self, **kw):
        app = request.env.user._os_vendor_app()
        if app and not app["both"]:
            return request.redirect("/my/supplier")
        return super().home(**kw)


class VendorPortal(SupplierPortal):

    def _company(self):
        user = request.env.user
        return user._os_vendor() if user._os_vendor_on() else None

    def _say(self, url, text, kind="ok"):
        request.session["os_vendor_said"] = [kind, str(text)[:400]]
        return request.redirect(url)

    def _page(self, template, values):
        values["said"] = request.session.pop("os_vendor_said", None)
        return request.render(template, values)

    # ------------------------------------------------------------ home
    @http.route()
    def home(self, **kw):
        company = self._company()
        if not company:
            return super().home(**kw)
        return self._page("ordershed_vendor.home", {"company": company, "home": company._os_vendor_home(), "welcome": kw.get("welcome"), "page_name": "supplier"})

    @http.route("/my/supplier/pause", type="http", auth="user", methods=["POST"], website=True)
    def pause(self, **kw):
        company = self._company()
        if company:
            company.os_paused = not company.os_paused
        return self._say("/my/supplier", "New jobs are paused. Orders you have go on." if company and company.os_paused else "You will get new jobs again.")

    # ------------------------------------------------------------ verification
    @http.route(["/my/supplier/verify", "/my/supplier/verify/<string:key>"], type="http", auth="user", methods=["GET", "POST"], website=True)
    def verify(self, key=None, **post):
        company = self._company()
        if not company:
            return request.redirect("/suppliers/join")
        check = company._os_check()
        if key not in KEYS:
            key = next((s.key for s in check.section_ids if s.state in ("fix", "todo")), KEYS[0])
        error = None
        if request.httprequest.method == "POST":
            try:
                with request.env.cr.savepoint():
                    getattr(self, "_save_" + key)(company, check, post)
                    ready = key != "documents" or not self._docs_left(check)
                    if ready:
                        check._filled(key)
            except (UserError, ValidationError) as exc:
                error = str(exc)
            else:
                if not ready:
                    return self._say("/my/supplier/verify/documents", "Saved. Still needed: %s." % ", ".join(self._docs_left(check)))
                left = next((s.key for s in check.section_ids if s.state in ("fix", "todo")), None)
                return self._say("/my/supplier/verify/%s" % left if left else "/my/supplier/verify/%s" % key, "Saved.")
        states = request.env["res.country.state"].sudo().search([("country_id", "=", (company.country_id or request.env.ref("base.in")).id)], order="name")
        return self._page("ordershed_vendor.verify", {
            "company": company, "check": check, "key": key, "sections": [(check._section(k), l, h if check.in_india else ABROAD.get(k, h)) for k, l, h in SECTIONS], "error": error, "values": post,
            "types": TYPES, "states": states, "doc_kinds": DOCS, "need": self._docs_needed(check), "left": check._missing(), "page_name": "verify",
            "groups": self._processes(), "bank": check.bank_id, "terms": TERMS_VERSION,
            "categories": request.env["product.category"].sudo().search([("parent_id.name", "in", ("Made", "Sourced", "Spares"))], order="name")})

    def _processes(self):
        Process, out = request.env["os.process"].sudo(), []
        for value, label in Process._fields["group"].selection:
            found = Process.search([("group", "=", value)])
            if found:
                out.append((label, found))
        return out

    def _docs_needed(self, check):
        if not check.in_india:
            return ["registration", "cheque"]
        return ([] if check.no_gst else ["gst"]) + ["pan", "cheque"] + (["udyam"] if check.udyam else [])

    def _docs_left(self, check):
        have = set(check.doc_ids.mapped("kind"))
        return [dict(DOCS)[k] for k in self._docs_needed(check) if k not in have]

    def _save_business(self, company, check, post):
        legal, kind = _clip(post.get("legal_name"), 160), post.get("kind")
        street, city, pin = _clip(post.get("street"), 200), _clip(post.get("city"), 80), _clip(post.get("zip"), 12)
        state = request.env["res.country.state"].sudo().browse(int(post["state_id"])).exists() if (post.get("state_id") or "").isdigit() else request.env["res.country.state"]
        if not (legal and kind in dict(TYPES) and street and city and pin):
            raise UserError("Please fill in the legal name, business type and full address.")
        vals = {"legal_name": legal, "kind": kind}
        address = {"name": legal, "street": street, "city": city, "zip": pin, "state_id": state.id if state.country_id == company.country_id else False}
        if check.in_india:
            gstin, pan = re.sub(r"\s", "", post.get("gstin") or "").upper(), re.sub(r"\s", "", post.get("pan") or "").upper()
            udyam, size, no_gst = re.sub(r"\s", "", post.get("udyam") or "").upper(), post.get("size"), bool(post.get("no_gst"))
            if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan):
                raise UserError("A PAN looks like ABCDE1234F. Please check it.")
            if not no_gst and not gstin_ok(gstin):
                raise UserError("This GSTIN has a typing mistake. Please check it against your certificate.")
            if not no_gst and gstin[2:12] != pan:
                raise UserError("The PAN is not the one inside this GSTIN. Please check both.")
            if udyam and not re.fullmatch(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}", udyam):
                raise UserError("A Udyam number looks like UDYAM-TN-02-0012345.")
            if udyam and size not in ("micro", "small", "medium"):
                raise UserError("Please choose micro, small or medium, as on your Udyam certificate.")
            if not re.fullmatch(r"[1-9]\d{5}", pin):
                raise UserError("A PIN code has 6 digits.")
            if not state:
                raise UserError("Please choose your state.")
            vals.update({"gstin": False if no_gst else gstin, "pan": pan, "no_gst": no_gst, "udyam": udyam or False, "size": size if udyam else False})
            address["vat"] = False if no_gst else gstin
            Pan = request.env["l10n_in.pan.entity"].sudo()
            entity = Pan.search([("name", "=", pan)], limit=1) or Pan.create({"name": pan})
            entity.write({"msme_type": vals["size"], "msme_number": vals["udyam"]})
            address["l10n_in_pan_entity_id"] = entity.id
            address["l10n_in_gst_treatment"] = "unregistered" if no_gst else "regular"
        else:
            number = _clip(post.get("registration"), 60)
            if not number:
                raise UserError("Please give your company registration or tax number.")
            address["os_registration"] = number
        company.write(address)
        check.write(vals)

    def _save_work(self, company, check, post):
        form = request.httprequest.form
        makes, sells = bool(post.get("makes")), bool(post.get("sells"))
        if not (makes or sells):
            raise UserError("Tick at least one: make parts, or sell from a catalogue.")
        processes = request.env["os.process"].sudo().browse([int(p) for p in form.getlist("process") if p.isdigit()]).exists()
        if makes and not processes:
            raise UserError("Choose the processes you run in your shop.")
        cats = request.env["product.category"].sudo().browse([int(c) for c in form.getlist("category") if c.isdigit()]).exists()
        rows = list(zip(form.getlist("m_name"), form.getlist("m_count"), form.getlist("m_size"), form.getlist("m_tol")))[:60]
        company.write({
            "os_makes": makes, "os_is_seller": sells, "os_supplier_type": "manufacturer" if makes else "distributor",
            "os_process_ids": [(6, 0, processes.ids if makes else [])], "os_category_ids": [(6, 0, cats.ids if sells else [])],
            "os_materials": _clip(post.get("materials"), 300), "os_brands": _clip(post.get("brands"), 300),
            "os_processes": ", ".join(processes.mapped("name"))[:300] if makes else _clip(post.get("brands"), 300),
            "os_machine_ids": [(5, 0, 0)] + [(0, 0, {"name": _clip(n, 120), "count": int(_num(c)) or 1, "size": _clip(s, 60), "tolerance": _clip(t, 60)}) for n, c, s, t in rows if makes and n.strip()]})

    def _save_bank(self, company, check, post):
        number, again = re.sub(r"[\s-]", "", post.get("number") or ""), re.sub(r"[\s-]", "", post.get("again") or "")
        holder, ifsc = _clip(post.get("holder"), 160), re.sub(r"\s", "", post.get("ifsc") or "").upper()
        bank = check.bank_id
        if bank and not number:  # unchanged: the number is never shown back in full
            number = again = bank.account_number
        if not holder or not number:
            raise UserError("Please fill in the account holder and account number.")
        if number != again:
            raise UserError("The two account numbers are not the same.")
        if check.in_india:
            if not re.fullmatch(r"\d{9,18}", number):
                raise UserError("An Indian account number has 9 to 18 digits.")
            if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", ifsc):
                raise UserError("An IFSC looks like SBIN0001234. Please check it.")
        elif not re.fullmatch(r"[A-Z0-9]{5,34}", number.upper()) or not re.fullmatch(r"[A-Z0-9]{8}([A-Z0-9]{3})?", ifsc):
            raise UserError("Please check the account number or IBAN, and the SWIFT code.")
        vals = {"account_number": number, "holder_name": holder, "bank_bic": ifsc}
        if bank:
            if any((bank[k] or "") != v for k, v in vals.items()):
                bank.write(vals)  # a changed account has to be confirmed again before it is paid
        else:
            request.env["res.partner.bank"].sudo().create(dict(vals, partner_id=company.id))

    def _save_documents(self, company, check, post):
        files, saved = request.httprequest.files, 0
        for kind, _label in DOCS:
            for upload in files.getlist("doc_" + kind)[:5]:
                if not getattr(upload, "filename", ""):
                    continue
                if len(check.doc_ids) >= 40:
                    raise UserError("That is enough documents. Remove old ones first.")
                name, data = _file(upload)
                if kind not in ("iso", "other"):
                    check.doc_ids.filtered(lambda d: d.kind == kind).unlink()
                request.env["os.vendor.doc"].sudo().create({"check_id": check.id, "kind": kind, "name": name, "file": data, "expires_on": _date(post.get("until_iso")) if kind == "iso" else False})
                saved += 1
        if not saved and self._docs_left(check):
            raise UserError("Please choose the files: %s." % ", ".join(self._docs_left(check)))

    def _save_agreement(self, company, check, post):
        name = _clip(post.get("agreed_by"), 120)
        if not (post.get("nda") and post.get("terms") and name):
            raise UserError("Please tick both boxes and type your full name.")
        check.write({"agreed_on": fields.Datetime.now(), "agreed_by": name, "agreed_ip": request.httprequest.remote_addr, "agreed_version": TERMS_VERSION})

    @http.route("/my/supplier/submit", type="http", auth="user", methods=["POST"], website=True)
    def submit(self, **kw):
        company = self._company()
        if not company:
            return request.redirect("/my")
        try:
            company._os_check()._submit()
        except UserError as exc:
            return self._say("/my/supplier/verify", exc, "bad")
        return self._say("/my/supplier", "Sent. We check your details and email you the result.")

    @http.route("/my/supplier/doc/<int:doc_id>", type="http", auth="user")
    def doc(self, doc_id, **kw):
        company = self._company()
        doc = request.env["os.vendor.doc"].sudo().browse(doc_id).exists()
        if not (company and doc and doc.check_id.shop_id == company):
            raise NotFound()
        return _give(doc, doc.name)

    # ------------------------------------------------------------ jobs: drawings and prices only after the agreement
    def _may_quote(self, company, job_id):
        job = self._job(company, job_id)
        check = company._os_check()
        return bool(job) and (job.is_sample or company._os_verified() or bool(check.agreed_on and check._section("business").state in ("sent", "ok")))

    @http.route()
    def drawing(self, job_id, **kw):
        company = self._company()
        if company and not self._may_quote(company, job_id):
            return self._say("/my/supplier/verify", "Fill in your business details and accept the agreement to open drawings.", "bad")
        return super().drawing(job_id, **kw)

    @http.route()
    def quote(self, job_id, **post):
        company = self._company()
        if company and not self._may_quote(company, job_id):
            return self._say("/my/supplier/verify", "Fill in your business details and accept the agreement to send prices.", "bad")
        return super().quote(job_id, **post)

    # ------------------------------------------------------------ orders
    def _order(self, order_id):
        company = self._company()
        po = request.env["purchase.order"].sudo().browse(order_id).exists() if company else None
        return po if po and po.partner_id.commercial_partner_id == company and po.os_answer and po.state in ("purchase", "done", "cancel") else None

    @http.route("/my/supply", type="http", auth="user", website=True)
    def orders(self, **kw):
        company = self._company()
        if not company:
            return request.redirect("/my")
        return self._page("ordershed_vendor.orders", {"orders": company._os_supply_orders(), "page_name": "supply"})

    @http.route("/my/supply/<int:order_id>", type="http", auth="user", website=True)
    def order(self, order_id, **kw):
        po = self._order(order_id)
        if not po:
            return request.redirect("/my/supply")
        company = self._company()
        job = request.env["os.supplier.job"].sudo().search([("purchase_id", "=", po.id)], limit=1)
        return self._page("ordershed_vendor.order", {
            "po": po, "job": job, "stages": STAGES, "kinds": FILES, "missing": po._os_missing_files(), "bar": po._os_stage(), "to_ship": sum(l._os_to_ship() for l in po.order_line if not l.display_type),
            "pays": [r for r in company._os_payouts()["rows"] if r["po"] == po], "bills": po.invoice_ids.filtered(lambda m: m.move_type == "in_invoice" and m.state != "cancel"),
            "updates": po.os_update_ids.sorted("id", reverse=True), "today": fields.Date.context_today(po), "page_name": "supply"})

    def _do(self, order_id, work, done, anchor=""):
        po = self._order(order_id)
        if not po:
            return request.redirect("/my/supply")
        url = "/my/supply/%d%s" % (po.id, anchor)
        try:
            with request.env.cr.savepoint():
                po._os_one_at_a_time()
                work(po)
        except (UserError, ValidationError) as exc:
            return self._say(url, exc, "bad")
        return self._say(url, done)

    @http.route("/my/supply/<int:order_id>/answer", type="http", auth="user", methods=["POST"], website=True)
    def answer(self, order_id, answer=None, promised=None, why=None, **kw):
        me = request.env.user.partner_id
        if answer == "yes":
            return self._do(order_id, lambda po: po._os_accept(_date(promised), me), "Order accepted.")
        return self._do(order_id, lambda po: po._os_decline(_clip(why, 300), me), "Declined. Thank you for telling us.")

    @http.route("/my/supply/<int:order_id>/update", type="http", auth="user", methods=["POST"], website=True)
    def update(self, order_id, step=None, note=None, expected=None, **kw):
        def work(po):
            if step == "sent":
                raise UserError("Create a shipment to say the parts have left.")
            po._os_update(step, _clip(note, 1000), _date(expected), request.env.user.partner_id)
        return self._do(order_id, work, "Updated. Our team sees it now.")

    @http.route("/my/supply/<int:order_id>/file", type="http", auth="user", methods=["POST"], website=True)
    def add_file(self, order_id, kind=None, ref=None, **kw):
        def work(po):
            if not po._os_open_for_shop():
                raise UserError("Accept the order first.")
            if kind not in dict(FILES):
                raise UserError("Please choose what the file is.")
            uploads = [u for u in request.httprequest.files.getlist("files") if getattr(u, "filename", "")][:10]
            if not uploads:
                raise UserError("Please choose a file.")
            if len(po.os_file_ids) + len(uploads) > 80:
                raise UserError("This order has enough files.")
            for upload in uploads:
                name, data = _file(upload)
                request.env["os.vendor.file"].sudo().create({"purchase_id": po.id, "kind": kind, "name": name, "file": data, "ref": _clip(ref, 60) or False})
            if kind != "photo":
                po.os_file_ids.filtered(lambda f: f.kind == kind and f.state == "fix").unlink()
                po._os_todo("Check a certificate from the shop", dict(FILES)[kind])
        return self._do(order_id, work, "File sent.", "#files")

    @http.route("/my/supply/file/<int:file_id>", type="http", auth="user")
    def get_file(self, file_id, **kw):
        f = request.env["os.vendor.file"].sudo().browse(file_id).exists()
        if not (f and self._order(f.purchase_id.id)):
            raise NotFound()
        return _give(f, f.name)

    @http.route("/my/supply/file/<int:file_id>/remove", type="http", auth="user", methods=["POST"], website=True)
    def remove_file(self, file_id, **kw):
        f = request.env["os.vendor.file"].sudo().browse(file_id).exists()
        if not f or not self._order(f.purchase_id.id):
            return request.redirect("/my/supply")

        def work(po):
            if f.state == "ok":
                raise UserError("This file is already accepted, so it stays.")
            f.unlink()
        return self._do(f.purchase_id.id, work, "File removed.", "#files")

    @http.route("/my/supply/<int:order_id>/invoice", type="http", auth="user", methods=["POST"], website=True)
    def invoice(self, order_id, number=None, date=None, total=None, invoice_file=None, **kw):
        def work(po):
            if not po._os_open_for_shop():
                raise UserError("Accept the order first.")
            if not _clip(number, 40) or not _date(date) or _num(total) <= 0:
                raise UserError("Please give the invoice number, date and total.")
            name, data = _file(invoice_file)
            po._os_bill_from_upload(_clip(number, 40), _date(date), _num(total), name, data.content)
        return self._do(order_id, work, "Invoice sent. Our accounts team checks it against what we received.", "#invoice")

    # ------------------------------------------------------------ shipments
    @http.route("/my/supply/<int:order_id>/ship", type="http", auth="user", methods=["GET", "POST"], website=True)
    def ship(self, order_id, **post):
        po = self._order(order_id)
        if not po or not po._os_open_for_shop():
            return request.redirect("/my/supply")
        error = None
        if request.httprequest.method == "POST":
            form = request.httprequest.form
            quantities = {int(k[4:]): _num(v) for k, v in post.items() if k.startswith("qty_") and k[4:].isdigit()}
            boxes = [{"contents": _clip(c, 200), "qty": _num(q), "weight": _num(w), "length": _num(a), "width": _num(b), "height": _num(h)} for c, q, w, a, b, h in zip(
                *(form.getlist("b_" + k) for k in ("contents", "qty", "weight", "l", "w", "h")))]
            try:
                with request.env.cr.savepoint():
                    po._os_one_at_a_time()
                    shipment = request.env["os.vendor.shipment"].sudo()._make(po, quantities, boxes)
                return self._say("/my/supply/shipment/%d" % shipment.id, "Shipment %s is ready. Print the labels, then enter the transporter." % shipment.name)
            except (UserError, ValidationError) as exc:
                error = str(exc)
        return self._page("ordershed_vendor.ship", {"po": po, "error": error, "missing": po._os_missing_files(), "page_name": "supply",
                                                    "lines": [(l, l._os_to_ship()) for l in po.order_line if not l.display_type]})

    def _shipment(self, ship_id):
        s = request.env["os.vendor.shipment"].sudo().browse(ship_id).exists()
        return s if s and self._order(s.purchase_id.id) else None

    @http.route("/my/supply/shipment/<int:ship_id>", type="http", auth="user", methods=["GET", "POST"], website=True)
    def shipment(self, ship_id, do=None, **post):
        s = self._shipment(ship_id)
        if not s:
            return request.redirect("/my/supply")
        if request.httprequest.method == "POST":
            try:
                with request.env.cr.savepoint():
                    if do == "cancel":
                        s._cancel()
                    else:
                        s._send({"carrier": _clip(post.get("carrier"), 80), "tracking": _clip(post.get("tracking"), 60), "vehicle": _clip(post.get("vehicle"), 20).upper(),
                                 "eway": _clip(post.get("eway"), 20), "eta": _date(post.get("eta"))}, request.env.user.partner_id)
            except (UserError, ValidationError) as exc:
                return self._say("/my/supply/shipment/%d" % s.id, exc, "bad")
            return self._say("/my/supply/%d" % s.purchase_id.id if do == "cancel" else "/my/supply/shipment/%d" % s.id, "Shipment cancelled." if do == "cancel" else "Marked as sent. Our team is told.")
        return self._page("ordershed_vendor.shipment", {"s": s, "po": s.purchase_id, "page_name": "supply"})

    @http.route("/my/supply/shipment/<int:ship_id>/<any(packing,labels):what>.pdf", type="http", auth="user")
    def shipment_pdf(self, ship_id, what, **kw):
        s = self._shipment(ship_id)
        if not s:
            raise NotFound()
        pdf = request.env["ir.actions.report"].sudo().with_company(s.purchase_id.company_id)._render_qweb_pdf("ordershed_vendor.report_%s" % what, [s.id])[0]
        return request.make_response(pdf, headers=[("Content-Type", "application/pdf"), ("Content-Disposition", content_disposition(
            "%s-%s.pdf" % (s.name.replace("/", "-"), what), disposition_type="inline"))])

    # ------------------------------------------------------------ payouts
    @http.route("/my/payouts", type="http", auth="user", website=True)
    def payouts(self, **kw):
        company = self._company()
        if not company:
            return request.redirect("/my")
        return self._page("ordershed_vendor.payouts", {"pay": company._os_payouts(), "bank": company._os_check().bank_id, "page_name": "payouts"})

    @http.route("/my/payouts/advice/<int:payment_id>.pdf", type="http", auth="user")
    def advice(self, payment_id, **kw):
        company = self._company()
        payment = request.env["account.payment"].sudo().browse(payment_id).exists()
        if not company or not payment or payment.partner_id.commercial_partner_id != company or payment.payment_type != "outbound":
            raise NotFound()
        pdf = request.env["ir.actions.report"].sudo().with_company(payment.company_id)._render_qweb_pdf("ordershed_docs.report_payment_doc", [payment.id])[0]
        return request.make_response(pdf, headers=[("Content-Type", "application/pdf"), ("Content-Disposition", content_disposition("payment-%s.pdf" % payment.id, disposition_type="inline"))])


class VendorCatalogue(SellerCatalogue):

    def _vendor(self):
        seller = self._seller()
        return seller.sudo() if seller and request.env["res.users"]._os_vendor_on() else None

    @http.route()
    def catalogue(self, **kw):
        seller = self._vendor()
        if not seller:
            return super().catalogue(**kw)
        items = request.env["os.seller.listing"].sudo().search([("seller_id", "=", seller.id)])
        return request.render("ordershed_vendor.stock", {
            "items": items, "msg": kw.get("msg"), "count": kw.get("count"), "markup": request.env.company.os_markup_percent, "page_name": "catalogue",
            "said": request.session.pop("os_vendor_said", None), "verified": seller._os_verified()})

    @http.route("/my/catalogue/<int:item_id>/move", type="http", auth="user", methods=["POST"], website=True)
    def move(self, item_id, kind=None, qty=None, note=None, **kw):
        seller = self._vendor()
        item = seller and self._item(seller, item_id)
        if not item:
            return request.redirect("/my/catalogue")
        said = ["ok", "Stock updated."]
        try:
            if kind not in ("added", "removed", "counted"):
                raise UserError("Please choose what happened.")
            with request.env.cr.savepoint():
                item._stock_change(kind, _count(qty), request.env.user.name, _clip(note, 200))
        except UserError as exc:
            said = ["bad", str(exc)]
        request.session["os_vendor_said"] = said
        return request.redirect("/my/catalogue/%d/history" % item.id if kw.get("back") else "/my/catalogue")

    @http.route("/my/catalogue/<int:item_id>/history", type="http", auth="user", website=True)
    def history(self, item_id, **kw):
        seller = self._vendor()
        item = seller and self._item(seller, item_id)
        if not item:
            return request.redirect("/my/catalogue")
        return request.render("ordershed_vendor.stock_history", {"item": item, "moves": item.move_ids[:200], "page_name": "catalogue", "said": request.session.pop("os_vendor_said", None)})


class BuyerSide(OrderDocumentsPortal):

    @http.route()
    def os_order_document(self, order_id, kind, res_id, access_token=None, download=False, **kw):
        if kind != "file":
            return super().os_order_document(order_id, kind, res_id, access_token=access_token, download=download, **kw)
        try:
            order = self._document_check_access("sale.order", order_id, access_token=access_token).sudo()
        except (AccessError, MissingError):
            return request.redirect("/my")
        if not any(d["kind"] == "file" and d["res_id"] == res_id for d in order.os_portal_documents()):
            raise NotFound()
        f = request.env["os.vendor.file"].sudo().browse(res_id)
        ext = f.name.lower().rsplit(".", 1)[-1]
        return _give(f, "%s-%s.%s" % (order.name.replace("/", "-"), f.kind, ext))  # the shop's own file name could name the shop

    @http.route("/my/orders/<int:order_id>/says", type="http", auth="user", methods=["POST"], website=True)
    def says(self, order_id, step=None, note=None, **kw):
        try:
            order = self._document_check_access("sale.order", order_id).sudo()
        except (AccessError, MissingError):
            return request.redirect("/my")
        try:
            with request.env.cr.savepoint():
                order._os_buyer_says(step, _clip(note, 1000), request.env.user.partner_id)
            request.session["os_vendor_said"] = ["ok", "Thank you. We have noted it."]
        except UserError as exc:
            request.session["os_vendor_said"] = ["bad", str(exc)]
        return request.redirect(order.get_portal_url())
