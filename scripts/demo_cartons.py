# Seed a demo corrugated-box factory in OrderShed Floor and run its business end to end.
# Run through scripts/demo_build.sh (seed script argument). Everything here is invented.
from datetime import date, timedelta

from odoo import Command

import os

# local demos use "floor-demo"; a server sets its own in .env
DEMO_PASSWORD = os.environ.get("FLOOR_DEMO_PASSWORD") or "floor-demo"

today = date.today()
company = env.company
IN, TN = env.ref("base.in"), env.ref("base.state_in_tn")
company.write({
    "name": "Demo Cartons", "street": "SIPCOT Phase 2", "city": "Hosur", "zip": "635109",
    "country_id": IN.id, "state_id": TN.id, "email": "office@example.com",
})
if company.currency_id != env.ref("base.INR"):
    env.ref("base.INR").active = True
    company.currency_id = env.ref("base.INR")
if not env["account.account"].search_count([("company_ids", "in", company.id)]):
    env["account.chart.template"].try_loading("in", company, install_demo=False)

gst = env["account.tax"].with_context(active_test=False).search(
    [("type_tax_use", "=", "sale"), ("amount", "=", 5), ("name", "ilike", "5% GST S")], limit=1)
if gst:
    gst.active = True
    gst.children_tax_ids.active = True
    company.account_sale_tax_id = gst

admin = env.ref("base.user_admin")
admin.write({"name": "Plant Head", "password": DEMO_PASSWORD, "tour_enabled": False})
admin.group_ids = [Command.link(env.ref(x).id) for x in (
    "mrp.group_mrp_routings", "mrp.group_mrp_manager", "stock.group_stock_manager",
    "sales_team.group_sale_manager", "account.group_account_manager",
    "quality_control_oca.group_quality_control_manager", "uom.group_uom",
) if env.ref(x, raise_if_not_found=False)]

unit, kg = env.ref("uom.product_uom_unit"), env.ref("uom.product_uom_kgm")
Partner, Product, Test = env["res.partner"], env["product.product"], env["qc.test"]


def partner(name, city, **kw):
    return Partner.create({"name": name, "city": city, "is_company": True,
                           "country_id": IN.id, "state_id": TN.id, **kw})


foods = partner("Kaveri Foods", "Hosur", email="purchase@example.com")
autoparts = partner("Vel Auto Parts", "Hosur", email="stores@example.com")
garments = partner("Thendral Garments", "Tiruppur", email="merch@example.com")
mill = partner("Southern Paper Mills", "Erode", email="sales@example.com")
glue = partner("Hosur Adhesives", "Hosur", email="orders@example.com")

wc = {name: env["mrp.workcenter"].create({"name": name, "costs_hour": cost}) for name, cost in (
    ("Corrugator line", 2400), ("Flexo printer-slotter", 1500), ("Rotary die cutter", 1100),
    ("Folder-gluer", 900), ("Bundling and strapping", 300))}


def ql(name):
    return Command.create({"name": name, "type": "qualitative", "ql_values": [
        Command.create({"name": "OK", "ok": True}), Command.create({"name": "Not OK", "ok": False})]})


def qt(name, lo, hi):
    return Command.create({"name": name, "type": "quantitative", "min_value": lo, "max_value": hi,
                           "uom_id": unit.id})


incoming_test = Test.create({"name": "Paper roll check", "test_lines": [
    qt("Grammage (GSM)", 145, 155), qt("Moisture (%)", 6, 9), ql("Mill test certificate received")]})
final_test = Test.create({"name": "Box quality check", "test_lines": [
    qt("Bursting strength (kg/cm²)", 8, 20), qt("Box compression (kgf)", 250, 600),
    ql("Print registration and colour"), ql("Dimensions within ±2 mm")]})
receipt_trigger = env["qc.trigger"].search(
    [("picking_type_id", "=", env.ref("stock.warehouse0").in_type_id.id)], limit=1)


def raw(name, code, price, seller, tested=False):
    return Product.create({
        "name": name, "default_code": code, "type": "consu", "is_storable": True,
        "sale_ok": False, "purchase_ok": True, "uom_id": kg.id, "standard_price": price,
        "seller_ids": [Command.create({"partner_id": seller.id, "price": price, "delay": 3})],
        "qc_triggers": [Command.create({"trigger": receipt_trigger.id, "test": incoming_test.id})]
        if tested and receipt_trigger else [],
    })


liner = raw("Kraft liner 150 GSM", "RM-KL-150", 42, mill, tested=True)
fluting = raw("Fluting medium 120 GSM", "RM-FM-120", 36, mill)
starch = raw("Starch adhesive", "RM-ST-01", 38, glue)
ink = raw("Flexo ink, water based", "RM-INK-01", 310, glue)


def box(name, code, price, bom_lines, ops):
    product = Product.create({
        "name": name, "default_code": code, "type": "consu", "is_storable": True,
        "sale_ok": True, "list_price": price,
        "taxes_id": [Command.set(company.account_sale_tax_id.ids)],
    })
    env["mrp.bom"].create({
        "product_tmpl_id": product.product_tmpl_id.id, "product_qty": 1,
        "bom_line_ids": [Command.create({"product_id": p.id, "product_qty": q}) for p, q in bom_lines],
        "operation_ids": [Command.create({"name": n, "workcenter_id": wc[w].id, "time_cycle_manual": t})
                          for n, w, t in ops],
    })
    return product


ply3 = box("3-ply shipper box 400 × 300 × 250 mm, 1-colour print", "BX-3P-403025", 18.5,
           [(liner, 0.28), (fluting, 0.16), (starch, 0.012), (ink, 0.002)],
           [("Corrugating", "Corrugator line", 0.02), ("Printing and slotting", "Flexo printer-slotter", 0.03),
            ("Folding and gluing", "Folder-gluer", 0.02), ("Bundling", "Bundling and strapping", 0.01)])
ply5 = box("5-ply heavy-duty box 600 × 400 × 400 mm", "BX-5P-604040", 62,
           [(liner, 0.85), (fluting, 0.62), (starch, 0.04)],
           [("Corrugating", "Corrugator line", 0.04), ("Die cutting", "Rotary die cutter", 0.05),
            ("Folding and gluing", "Folder-gluer", 0.03), ("Bundling", "Bundling and strapping", 0.02)])

Lead = env["crm.lead"]
won = Lead.create({"name": "Shipper boxes, 20,000 a month", "partner_id": foods.id, "type": "opportunity",
                   "expected_revenue": 370000 * 12, "probability": 90, "user_id": admin.id})
Lead.create({"name": "Heavy-duty boxes for brake parts", "partner_id": autoparts.id, "type": "opportunity",
             "expected_revenue": 310000 * 6, "probability": 60, "user_id": admin.id})
Lead.create({"name": "Garment export cartons, trial lot", "partner_id": garments.id, "type": "opportunity",
             "expected_revenue": 450000, "probability": 20, "user_id": admin.id})


def receive(po):
    receipt = po.picking_ids[:1]
    for move in receipt.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    receipt.button_validate()
    for insp in env["qc.inspection"].search([("picking_id", "=", receipt.id)]):
        for line in insp.inspection_lines:
            if line.question_type == "quantitative":
                line.quantitative_value = round((line.min_value + line.max_value) / 2, 1)
            else:
                line.qualitative_value = line.possible_ql_values.filtered("ok")[:1]
        insp.action_confirm()


def ship(order):
    delivery = order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
    delivery.action_assign()
    for move in delivery.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    delivery.button_validate()


SO, PO, MO = env["sale.order"], env["purchase.order"], env["mrp.production"]

# Order 1: 20,000 shipper boxes, start to finish
order = SO.create({"partner_id": foods.id, "client_order_ref": "KF/PO/2291", "opportunity_id": won.id,
                   "order_line": [Command.create({"product_id": ply3.id, "product_uom_qty": 20000,
                                                  "price_unit": 18.5})]})
order.action_confirm()
po = PO.create({"partner_id": mill.id, "origin": order.name, "order_line": [
    Command.create({"product_id": liner.id, "product_qty": 12000, "price_unit": 42}),
    Command.create({"product_id": fluting.id, "product_qty": 8000, "price_unit": 36})]})
po.button_confirm()
receive(po)
po.action_create_invoice()
bill = po.invoice_ids[:1]
bill.invoice_date = today
bill.action_post()
po2 = PO.create({"partner_id": glue.id, "order_line": [
    Command.create({"product_id": starch.id, "product_qty": 600, "price_unit": 38}),
    Command.create({"product_id": ink.id, "product_qty": 60, "price_unit": 310})]})
po2.button_confirm()
receive(po2)

mo = MO.create({"product_id": ply3.id, "product_qty": 20000, "origin": order.name,
                "bom_id": env["mrp.bom"]._bom_find(ply3)[ply3].id})
mo.action_confirm()
mo.action_assign()
for wo in mo.workorder_ids.sorted("id"):
    wo.button_start()
    wo.button_finish()
mo.qty_producing = 20000
for move in mo.move_raw_ids:
    move.picked = True
mo.button_mark_done()

Inspection = env["qc.inspection"]
final = Inspection.create({"object_id": f"product.product,{ply3.id}", "qty": 20000, "test": final_test.id,
                           "inspection_lines": Inspection._prepare_inspection_lines(final_test)})
for line, value in zip(final.inspection_lines, (10.4, 380, None, None)):
    if line.question_type == "quantitative":
        line.quantitative_value = value
    else:
        line.qualitative_value = line.possible_ql_values.filtered("ok")[:1]
final.action_confirm()
ship(order)
order._create_invoices().action_post()

# Order 2: heavy-duty boxes, running on the corrugator now
order2 = SO.create({"partner_id": autoparts.id, "client_order_ref": "VAP-0417",
                    "commitment_date": today + timedelta(days=4),
                    "order_line": [Command.create({"product_id": ply5.id, "product_uom_qty": 5000,
                                                   "price_unit": 62})]})
order2.action_confirm()
mo2 = MO.create({"product_id": ply5.id, "product_qty": 5000, "origin": order2.name,
                 "bom_id": env["mrp.bom"]._bom_find(ply5)[ply5].id,
                 "date_deadline": today + timedelta(days=3)})
mo2.action_confirm()
mo2.action_assign()
mo2.action_start()
mo2.workorder_ids.sorted("id")[:1].button_start()

# Order 3: repeat order for shipper boxes, waiting for paper
order3 = SO.create({"partner_id": foods.id, "client_order_ref": "KF/PO/2318",
                    "order_line": [Command.create({"product_id": ply3.id, "product_uom_qty": 30000,
                                                   "price_unit": 18.5})]})
order3.action_confirm()
mo3 = MO.create({"product_id": ply3.id, "product_qty": 30000, "origin": order3.name,
                 "bom_id": env["mrp.bom"]._bom_find(ply3)[ply3].id})
mo3.action_confirm()
PO.create({"partner_id": mill.id, "origin": order3.name, "order_line": [
    Command.create({"product_id": liner.id, "product_qty": 9000, "price_unit": 42})]}).button_confirm()

# a quotation still with the customer
SO.create({"partner_id": garments.id, "order_line": [
    Command.create({"product_id": ply5.id, "product_uom_qty": 2000, "price_unit": 66})]})

# machines and maintenance
Equipment = env["maintenance.equipment"]
kind = env["maintenance.kind"].create({"name": "Monthly service"})
for name, serial in (("Corrugator line", "COR-2017-0091"), ("Flexo printer-slotter", "FPS-2020-0344"),
                     ("Rotary die cutter", "RDC-2019-0127"), ("Boiler", "BLR-2016-0018")):
    eq = Equipment.create({"name": name, "serial_no": serial})
    env["maintenance.plan"].create({
        "equipment_id": eq.id, "name": f"Monthly service: {name}", "interval": 1, "interval_step": "month",
        "start_maintenance_date": today, "duration": 3, "maintenance_plan_horizon": 2,
        "planning_step": "month", "maintenance_kind_id": kind.id})
Equipment._cron_generate_requests()
env["maintenance.request"].create({
    "name": "Glue roll gap drifting on single facer",
    "equipment_id": Equipment.search([("name", "=", "Corrugator line")]).id,
    "maintenance_type": "corrective", "priority": "2"})

# quality issue
origin = env["mgmtsystem.nonconformity.origin"].search([], limit=1) or env[
    "mgmtsystem.nonconformity.origin"].create({"name": "Customer complaint"})
env["mgmtsystem.nonconformity"].create({
    "name": "Print smudge on 600 shipper boxes", "partner_id": foods.id,
    "responsible_user_id": admin.id, "manager_user_id": admin.id,
    "origin_ids": [Command.set(origin.ids)],
    "description": "Logo smudged on about 600 of 20,000 boxes from the night shift. Boxes held; "
                   "ink viscosity and anilox roll to be checked."})

# people
for name, job in (("Ramesh K", "Corrugator operator"), ("Selvi M", "Printer-slotter operator"),
                  ("Arun P", "Die cutter operator"), ("Lakshmi N", "Quality inspector"),
                  ("Mani V", "Maintenance fitter"), ("Priya S", "Dispatch and stores")):
    emp = env["hr.employee"].create({"name": name, "job_title": job})
    env["hr.attendance"].create({"employee_id": emp.id, "check_in": f"{today} 02:30:00"})

env.cr.commit()
print("cartons:", order.name, order.invoice_ids.mapped("amount_total"),
      MO.search_count([]), "production orders,", Inspection.search_count([]), "inspections")
