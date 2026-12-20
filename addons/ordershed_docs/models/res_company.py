from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    os_iec = fields.Char("IEC (import export code)")
    os_lut_arn = fields.Char("LUT ARN", help="Letter of Undertaking reference for exports without paying IGST.")
    os_lut_valid_to = fields.Date("LUT valid until")
    os_doc_footer = fields.Text(
        "Note on documents", default="Sourced locally from India. Questions: office@nautomationlabs.com")
