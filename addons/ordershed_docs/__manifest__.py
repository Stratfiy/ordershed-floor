# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "OrderShed Documents and AI",
    "summary": "A printable document at every step of an order: requirement summary, supplier RFQ, quote comparison, "
               "order acknowledgement, GRN, inspection report, certificate of conformance, ASN, packing list, "
               "carton labels, delivery challan and export commercial invoice. Turns on India e-invoice and e-way bill. "
               "AI reads a buyer's list into quote lines, writes the requirement summary and suggests HS codes; "
               "a person checks every line.",
    "version": "20.0.1.0.0",
    "category": "Sales",
    "author": "NAutomation Labs Private Limited",
    "website": "https://ordershed.com",
    "license": "LGPL-3",
    "depends": [
        "sale_stock", "purchase_stock", "account", "l10n_in", "l10n_in_edi", "l10n_in_ewaybill_stock",
        "ordershed_supplier", "ordershed_payouts", "floor_base",
    ],
    "data": [
        "security/ir.access.csv",
        "data/sequence_data.xml",
        "report/report_common.xml",
        "report/report_sale.xml",
        "report/report_supplier.xml",
        "report/report_stock.xml",
        "report/report_quality.xml",
        "report/report_invoice.xml",
        "report/report_payment.xml",
        "views/inspection_views.xml",
        "views/stock_picking_views.xml",
        "views/sale_order_views.xml",
        "views/account_move_views.xml",
        "views/res_company_views.xml",
        "views/product_views.xml",
        "views/portal_templates.xml",
        "wizard/ai_requirement_views.xml",
        "wizard/hs_code_views.xml",
    ],
    "installable": True,
}
