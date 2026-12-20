from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    os_is_export = fields.Boolean("Export invoice")
    os_port_loading = fields.Char("Port of loading")
    os_port_discharge = fields.Char("Port of discharge")
    os_final_destination = fields.Char("Final destination")
    os_country_origin = fields.Char("Country of origin", default="India")
    os_shipping_bill = fields.Char("Shipping bill no. and date")

    def os_lut_line(self):
        c = self.company_id
        if not c.os_lut_arn:
            return ""
        return "Supply meant for export under LUT %s without payment of IGST." % c.os_lut_arn
