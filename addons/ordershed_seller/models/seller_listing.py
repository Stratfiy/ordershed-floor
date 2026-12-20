import base64
import csv
import io
import re

from odoo import api, fields, models
from odoo.exceptions import UserError

HSN = re.compile(r"^\d{4}(\d{2}){0,2}$")
CSV_COLUMNS = ["part_number", "name", "brand", "hsn", "price", "moq", "lead_days", "stock", "description"]
MAX_ROWS = 2000


class SellerListing(models.Model):
    """One product a shop offers. The shop edits it on the portal; we review it once, then it
    is live on the shop with our markup. Stock and price changes go live straight away."""

    _name = "os.seller.listing"
    _description = "Seller catalogue item"
    _inherit = ["mail.thread"]
    _order = "seller_id, name"

    seller_id = fields.Many2one("res.partner", "Shop", required=True, index=True, tracking=True,
                                domain="[('os_is_seller', '=', True)]")
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    name = fields.Char("Product", required=True, tracking=True)
    part_number = fields.Char("Shop's part number", required=True, tracking=True)
    brand = fields.Char()
    hsn = fields.Char("HSN code", required=True, tracking=True)
    description = fields.Text()
    image = fields.Image(max_width=1024, max_height=1024)
    price = fields.Monetary("Shop price (before GST)", required=True, tracking=True)
    moq = fields.Float("Minimum order", default=1.0)
    lead_days = fields.Integer("Ships in (days)", default=3)
    stock_qty = fields.Float("In stock", tracking=True)
    stock_updated = fields.Datetime("Stock updated", readonly=True)
    state = fields.Selection(
        [("review", "Waiting for review"), ("live", "Live"), ("paused", "Paused"), ("rejected", "Not accepted")],
        default="review", required=True, tracking=True,
    )
    reject_reason = fields.Char(tracking=True)
    product_tmpl_id = fields.Many2one("product.template", "Product on the shop", readonly=True, copy=False)
    buyer_price = fields.Monetary("Buyer price (before GST)", compute="_compute_buyer_price")

    _part_unique = models.UniqueIndex("(seller_id, part_number)")

    @api.depends("price", "company_id.os_markup_percent")
    def _compute_buyer_price(self):
        for item in self:
            item.buyer_price = item.currency_id.round(item.price * (1 + item.company_id.os_markup_percent / 100.0))

    @api.constrains("hsn")
    def _check_hsn(self):
        for item in self:
            if not HSN.match((item.hsn or "").strip()):
                raise UserError(self.env._("HSN code must be 4, 6 or 8 digits (got %s).", item.hsn))

    @api.constrains("price", "moq", "stock_qty")
    def _check_numbers(self):
        for item in self:
            if item.price <= 0 or item.moq <= 0 or item.stock_qty < 0:
                raise UserError(self.env._("Price and minimum order must be above zero, stock cannot be negative."))

    # ------------------------------------------------------------------ seller side
    @api.model
    def _seller_values(self, vals):
        """Only the fields a shop may set from the portal, cleaned."""
        allowed = {"name", "part_number", "brand", "hsn", "description", "price", "moq", "lead_days", "stock_qty", "image"}
        clean = {k: v for k, v in vals.items() if k in allowed and v not in (None, "")}
        for key in ("name", "part_number", "brand", "hsn"):
            if key in clean:
                clean[key] = str(clean[key]).strip()[:120]
        for key in ("price", "moq", "stock_qty"):
            if key in clean:
                clean[key] = float(clean[key])
        if "lead_days" in clean:
            clean["lead_days"] = int(float(clean["lead_days"]))
        return clean

    def _seller_write(self, vals):
        """A shop edits its item. Name, HSN or description changes on a live item go back to review;
        price and stock go live at once."""
        self.ensure_one()
        vals = self._seller_values(vals)
        needs_review = self.state in ("live", "rejected") and any(
            k in vals and vals[k] != self[k] for k in ("name", "hsn", "description", "brand"))
        if "stock_qty" in vals:
            vals["stock_updated"] = fields.Datetime.now()
        if needs_review:
            vals["state"] = "review"
        self.write(vals)
        self._sync_product()
        return self

    @api.model
    def _seller_create(self, seller, vals):
        vals = self._seller_values(vals)
        vals.update(seller_id=seller.id, state="review", stock_updated=fields.Datetime.now())
        return self.create(vals)

    @api.model
    def _seller_import_csv(self, seller, content):
        """Add or update many items at once; matched on the shop's part number."""
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip().lower() for h in (reader.fieldnames or [])]
        if "part_number" not in headers or "price" not in headers:
            raise UserError(self.env._("The file needs at least the columns part_number and price. Download the template."))
        created = updated = 0
        errors = []
        for n, row in enumerate(reader, start=2):
            if n > MAX_ROWS + 1:
                errors.append(self.env._("Only the first %s rows were read.", MAX_ROWS))
                break
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            vals = {"part_number": row.get("part_number"), "name": row.get("name"), "brand": row.get("brand"),
                    "hsn": row.get("hsn"), "price": row.get("price"), "moq": row.get("moq"),
                    "lead_days": row.get("lead_days"), "stock_qty": row.get("stock"),
                    "description": row.get("description")}
            if not vals["part_number"]:
                continue
            try:
                with self.env.cr.savepoint():
                    item = self.search([("seller_id", "=", seller.id), ("part_number", "=", vals["part_number"])], limit=1)
                    if item:
                        item._seller_write(vals)
                        updated += 1
                    else:
                        self._seller_create(seller, vals)
                        created += 1
            except (UserError, ValueError) as e:
                errors.append(self.env._("Row %(n)s (%(part)s): %(err)s", n=n, part=vals["part_number"],
                                         err=getattr(e, "args", [str(e)])[0]))
        return {"created": created, "updated": updated, "errors": errors[:20]}

    # ------------------------------------------------------------------ our side
    def action_approve(self):
        for item in self:
            if not item.seller_id.os_is_seller:
                raise UserError(self.env._("%s is not set up as a seller.", item.seller_id.name))
            item.write({"state": "live", "reject_reason": False})
            item._sync_product()
        return True

    def action_reject(self):
        for item in self:
            item.write({"state": "rejected"})
            item._sync_product()
        return True

    def action_pause(self):
        self.write({"state": "paused"})
        self._sync_product()
        return True

    def action_resume(self):
        self.filtered(lambda i: i.state == "paused" and i.product_tmpl_id).write({"state": "live"})
        self._sync_product()
        return True

    def _sync_product(self):
        """Keep the shop product in line with the listing: price with markup, published only while live,
        the shop as supplier at its price."""
        for item in self.sudo():
            if item.state != "live" and not item.product_tmpl_id:
                continue
            company = item.company_id
            vals = {
                "name": item.name, "default_code": item.part_number, "description_sale": item.description or False,
                "list_price": item.buyer_price, "sale_ok": True, "purchase_ok": True, "type": "consu",
                "l10n_in_hsn_code": item.hsn, "is_published": item.state == "live",
                "company_id": company.id,
            }
            if item.image:
                vals["image_1920"] = item.image
            tmpl = item.product_tmpl_id
            if not tmpl:
                vals.update({
                    "taxes_id": [fields.Command.set(company.account_sale_tax_id.ids)],
                    "supplier_taxes_id": [fields.Command.set(company.account_purchase_tax_id.ids)],
                })
                tmpl = self.env["product.template"].create(vals)
                item.product_tmpl_id = tmpl
            else:
                tmpl.write(vals)
            info = tmpl.seller_ids.filtered(lambda s: s.partner_id == item.seller_id)[:1]
            info_vals = {"partner_id": item.seller_id.id, "price": item.price, "min_qty": item.moq,
                         "delay": item.lead_days, "product_code": item.part_number, "product_tmpl_id": tmpl.id}
            if info:
                info.write(info_vals)
            else:
                self.env["product.supplierinfo"].create(info_vals)

    @api.model
    def _csv_template(self):
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(CSV_COLUMNS)
        writer.writerow(["SA-6204", "Ball bearing 6204-2RS", "SKF", "84821011", "78.00", "10", "2", "500",
                         "Deep groove, sealed both sides"])
        return out.getvalue()


class ProductTemplate(models.Model):
    _inherit = "product.template"

    os_listing_ids = fields.One2many("os.seller.listing", "product_tmpl_id")
    os_seller_stock = fields.Float("Stock at the shop", compute="_compute_os_seller")
    os_seller_lead_days = fields.Integer("Ships in (days)", compute="_compute_os_seller")

    @api.depends("os_listing_ids.stock_qty", "os_listing_ids.state", "os_listing_ids.lead_days")
    def _compute_os_seller(self):
        for tmpl in self:
            live = tmpl.sudo().os_listing_ids.filtered(lambda i: i.state == "live")
            tmpl.os_seller_stock = sum(live.mapped("stock_qty"))
            tmpl.os_seller_lead_days = min(live.mapped("lead_days")) if live else 0
