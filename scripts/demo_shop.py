# Seed a demo machine shop in OrderShed Floor and run one OrderShed job end to end.
# Run inside `odoo-bin shell -d <db>`:  exec(open("scripts/demo_shop.py").read())
# The shop, people and parts are invented for demos.
from datetime import date, timedelta

from odoo import Command

import os

# local demos use "floor-demo"; a server sets its own in .env
DEMO_PASSWORD = os.environ.get("FLOOR_DEMO_PASSWORD") or "floor-demo"

today = date.today()
company = env.company
company.write(
    {
        "name": "Demo Precision Works",
        "street": "SIPCOT Phase 1",
        "city": "Hosur",
        "zip": "635126",
        "country_id": env.ref("base.in").id,
        "state_id": env.ref("base.state_in_tn").id,
        "email": "works@example.com",
        "primary_color": "#1D4F73",
        "secondary_color": "#B86B3A",
    }
)
if company.currency_id != env.ref("base.INR"):
    env.ref("base.INR").active = True
    company.currency_id = env.ref("base.INR")
if not env["account.account"].search_count([("company_ids", "in", company.id)]):
    env["account.chart.template"].try_loading("in", company, install_demo=False)

gst18 = env["account.tax"].with_context(active_test=False).search(
    [("type_tax_use", "=", "sale"), ("amount", "=", 18), ("name", "ilike", "18% GST S")], limit=1
)
if gst18:
    gst18.active = True  # Indian chart ships only some GST rates active
    gst18.children_tax_ids.active = True
    company.account_sale_tax_id = gst18

admin = env.ref("base.user_admin")
admin.write({"name": "Shop Owner", "password": DEMO_PASSWORD, "tour_enabled": False})
admin.group_ids = [
    Command.link(env.ref("mrp.group_mrp_routings").id),
    Command.link(env.ref("mrp.group_mrp_manager").id),
    Command.link(env.ref("stock.group_stock_manager").id),
    Command.link(env.ref("sales_team.group_sale_manager").id),
    Command.link(env.ref("account.group_account_manager").id),
    Command.link(env.ref("quality_control_oca.group_quality_control_manager").id),
]

Workcenter = env["mrp.workcenter"]
for name, cost in (("VMC-1", 900), ("CNC Lathe-1", 700), ("Deburr and wash", 250)):
    if not Workcenter.search([("name", "=", name)]):
        Workcenter.create({"name": name, "costs_hour": cost})

mm = env.ref("uom.product_uom_millimeter", raise_if_not_found=False) or env.ref(
    "uom.product_uom_unit"
)
Test = env["qc.test"]
test = Test.search([("name", "=", "Final inspection (OrderShed)")], limit=1)
if not test:
    test = Test.create(
        {
            "name": "Final inspection (OrderShed)",
            "test_lines": [
                Command.create(
                    {"name": "Outer diameter 40.00 mm", "type": "quantitative",
                     "min_value": 39.98, "max_value": 40.02, "uom_id": mm.id}
                ),
                Command.create(
                    {"name": "Bore 20 H7", "type": "quantitative",
                     "min_value": 20.00, "max_value": 20.021, "uom_id": mm.id}
                ),
                Command.create(
                    {"name": "Surface, burrs, anodising", "type": "qualitative",
                     "ql_values": [
                         Command.create({"name": "OK", "ok": True}),
                         Command.create({"name": "Not OK", "ok": False}),
                     ]}
                ),
            ],
        }
    )
company.ordershed_final_test_id = test

Job = env["ordershed.job.offer"]
offers = [
    dict(ordershed_ref="OS-24-0187", part_number="OS-10231", part_name="Mounting flange",
         material="Aluminium 6061-T6 bar, 45 mm", tolerance="±0.02 mm on OD and bore",
         finish="Clear anodised", quantity=50, unit_price=420, due_date=today + timedelta(days=12),
         notes="<p>Deburr all edges. Pack 10 per box with foam. Inspection report with every lot.</p>"),
    dict(ordershed_ref="OS-24-0191", part_number="OS-10412", part_name="Shaft sleeve",
         material="EN8 round bar, 32 mm", tolerance="±0.01 mm on bore",
         finish="Black oxide", quantity=200, unit_price=185, due_date=today + timedelta(days=18),
         notes="<p>Repeat part. Same drawing as last month.</p>"),
    dict(ordershed_ref="OS-24-0196", part_number="OS-10507", part_name="Sensor bracket",
         material="SS304 plate, 6 mm", tolerance="±0.05 mm",
         finish="Bead blasted", quantity=30, unit_price=960, due_date=today + timedelta(days=10),
         respond_by=f"{today + timedelta(days=1)} 18:00:00",
         notes="<p>New part for an export buyer. CMM report needed.</p>"),
    dict(ordershed_ref="OS-24-0179", part_number="OS-10118", part_name="Pump end cover",
         material="Cast iron FG260 blank", tolerance="±0.03 mm",
         finish="Primer", quantity=40, unit_price=610, due_date=today + timedelta(days=6)),
]
jobs = Job
for vals in offers:
    jobs |= Job.search([("ordershed_ref", "=", vals["ordershed_ref"])]) or Job.create(vals)


def stock_up(product, qty=1000):
    env["stock.quant"]._update_available_quantity(
        product, env.ref("stock.warehouse0").lot_stock_id, qty
    )


def produce(job):
    mo = job.production_id
    for move in mo.move_raw_ids:
        stock_up(move.product_id)
    mo.action_assign()
    mo.qty_producing = mo.product_qty
    mo.set_qty_producing() if hasattr(mo, "set_qty_producing") else None
    for move in mo.move_raw_ids:
        move.picked = True
    res = mo.button_mark_done()
    assert mo.state == "done", (mo.state, res)


def inspect(job, ok=True):
    job.action_inspect()
    insp = job.inspection_ids[:1]
    for line in insp.inspection_lines:
        if line.question_type == "quantitative":
            line.quantitative_value = (line.min_value + line.max_value) / 2
        else:
            line.qualitative_value = line.possible_ql_values.filtered(lambda v: v.ok == ok)[:1]
    insp.action_confirm()


def dispatch(job):
    picking = job.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
    picking.action_assign()
    for move in picking.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    picking.button_validate()


def get_paid(job):
    invoice = job.invoice_ids[:1]
    env["account.payment.register"].with_context(
        active_model="account.move", active_ids=invoice.ids
    ).create({}).action_create_payments()


# Job 1: the whole flow, offer to payment
flange = jobs[0]
if flange.state == "offered":
    flange.action_accept()
    produce(flange)
    inspect(flange)
    dispatch(flange)
    flange.action_create_invoice()
    get_paid(flange)
# Job 4: accepted and on the machines
cover = jobs[3]
if cover.state == "offered":
    cover.action_accept()
    produce_start = cover.production_id
    for move in produce_start.move_raw_ids:
        stock_up(move.product_id)
    produce_start.action_assign()
    produce_start.action_start()
    produce_start.workorder_ids[:1].button_start()
# Job 3: counter sent
bracket = jobs[2]
if bracket.state == "offered":
    bracket.write({"counter_price": 1050, "counter_note": "SS304 plate price went up this month."})
    bracket.action_counter()

env.cr.commit()
for job in jobs:
    job.invalidate_recordset()
    print(job.name, job.part_name, job.state, job.stage, job.progress)


# ----------------------------------------------------------------------
# The shop's own business, outside OrderShed: CRM, sales, purchase,
# incoming inspection, work orders on machines, maintenance, quality issues,
# people, helpdesk. All names are invented.
# ----------------------------------------------------------------------
Partner = env["res.partner"]
Product = env["product.product"]


def partner(name, city, **kw):
    return Partner.search([("name", "=", name)], limit=1) or Partner.create(
        {"name": name, "city": city, "is_company": True,
         "country_id": env.ref("base.in").id, "state_id": env.ref("base.state_in_tn").id, **kw}
    )


pumps = partner("Sri Lakshmi Pumps", "Coimbatore", email="purchase@example.com")
auto = partner("Krishna Auto Components", "Hosur", email="buyer@example.com")
metals = partner("Hosur Metal Mart", "Hosur", email="sales@example.com")

wc = {w.name: w for w in env["mrp.workcenter"].search([])}

# incoming inspection on raw material receipts
incoming_test = Test.search([("name", "=", "Incoming material check")], limit=1) or Test.create(
    {
        "name": "Incoming material check",
        "test_lines": [
            Command.create({"name": "Bar diameter 50 mm", "type": "quantitative",
                            "min_value": 49.5, "max_value": 50.5, "uom_id": mm.id}),
            Command.create({"name": "Mill test certificate received", "type": "qualitative",
                            "ql_values": [Command.create({"name": "Yes", "ok": True}),
                                          Command.create({"name": "No", "ok": False})]}),
        ],
    }
)
receipt_type = env.ref("stock.warehouse0").in_type_id
receipt_trigger = env["qc.trigger"].search([("picking_type_id", "=", receipt_type.id)], limit=1)

bar = Product.search([("default_code", "=", "RM-SS304-50")], limit=1)
if not bar:
    bar = Product.create({
        "name": "SS304 round bar 50 mm (per piece cut)", "default_code": "RM-SS304-50",
        "type": "consu", "is_storable": True, "sale_ok": False, "purchase_ok": True,
        "standard_price": 180,
        "seller_ids": [Command.create({"partner_id": metals.id, "price": 180, "delay": 2})],
        "qc_triggers": [Command.create({"trigger": receipt_trigger.id, "test": incoming_test.id})]
        if receipt_trigger else [],
    })

hub = Product.search([("default_code", "=", "SLP-IH-200")], limit=1)
if not hub:
    hub = Product.create({
        "name": "Impeller hub", "default_code": "SLP-IH-200", "type": "consu",
        "is_storable": True, "sale_ok": True, "list_price": 650,
        "taxes_id": [Command.set(company.account_sale_tax_id.ids)],
    })
    env["mrp.bom"].create({
        "product_tmpl_id": hub.product_tmpl_id.id, "product_qty": 1,
        "bom_line_ids": [Command.create({"product_id": bar.id, "product_qty": 1})],
        "operation_ids": [
            Command.create({"name": "Turning", "workcenter_id": wc["CNC Lathe-1"].id, "time_cycle_manual": 12}),
            Command.create({"name": "Keyway and holes", "workcenter_id": wc["VMC-1"].id, "time_cycle_manual": 8}),
            Command.create({"name": "Deburr and wash", "workcenter_id": wc["Deburr and wash"].id, "time_cycle_manual": 3}),
        ],
    })

# CRM: one won deal, one in the pipeline
Lead = env["crm.lead"]
if not Lead.search_count([]):
    Lead.create({"name": "Impeller hubs, monthly 100", "partner_id": pumps.id, "type": "opportunity",
                 "expected_revenue": 65000 * 12, "probability": 90, "user_id": admin.id})
    Lead.create({"name": "Brake caliper brackets, trial lot", "partner_id": auto.id, "type": "opportunity",
                 "expected_revenue": 240000, "probability": 30, "user_id": admin.id})
    Lead.create({"name": "Valve body machining, 500 per month", "partner_id": metals.id, "type": "opportunity",
                 "expected_revenue": 1800000, "probability": 10, "user_id": admin.id})

SO = env["sale.order"]
order = SO.search([("partner_id", "=", pumps.id)], limit=1)
if not order:
    order = SO.create({
        "partner_id": pumps.id, "client_order_ref": "PO-SLP-1142",
        "opportunity_id": Lead.search([("partner_id", "=", pumps.id)], limit=1).id,
        "order_line": [Command.create({"product_id": hub.id, "product_uom_qty": 100, "price_unit": 650})],
    })
    order.action_confirm()

    # buy the bars
    PO = env["purchase.order"]
    po = PO.create({"partner_id": metals.id, "origin": order.name,
                    "order_line": [Command.create({"product_id": bar.id, "product_qty": 100, "price_unit": 180})]})
    po.button_confirm()
    receipt = po.picking_ids[:1]
    for move in receipt.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    receipt.button_validate()
    for insp in env["qc.inspection"].search([("picking_id", "=", receipt.id)]):
        for line in insp.inspection_lines:
            if line.question_type == "quantitative":
                line.quantitative_value = 50.1
            else:
                line.qualitative_value = line.possible_ql_values.filtered("ok")[:1]
        insp.action_confirm()
    po.action_create_invoice()
    bill = po.invoice_ids[:1]
    bill.invoice_date = today
    bill.action_post()

    # make the hubs, operation by operation
    bom = env["mrp.bom"]._bom_find(hub)[hub]
    mo = env["mrp.production"].create({"product_id": hub.id, "product_qty": 100, "bom_id": bom.id,
                                       "origin": order.name})
    mo.action_confirm()
    mo.action_assign()
    for wo in mo.workorder_ids.sorted("id"):
        wo.button_start()
        wo.button_finish()
    mo.qty_producing = 100
    for move in mo.move_raw_ids:
        move.picked = True
    mo.button_mark_done()

    # ship and invoice
    delivery = order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel"))
    delivery.action_assign()
    for move in delivery.move_ids:
        move.quantity = move.product_uom_qty
        move.picked = True
    delivery.button_validate()
    inv = order._create_invoices()
    inv.action_post()

    # second order for the other customer, waiting on the machines
    order2 = SO.create({
        "partner_id": auto.id, "client_order_ref": "KAC/PO/0098",
        "order_line": [Command.create({"product_id": hub.id, "product_uom_qty": 40, "price_unit": 680})],
    })
    order2.action_confirm()
    mo2 = env["mrp.production"].create({"product_id": hub.id, "product_qty": 40, "bom_id": bom.id,
                                        "origin": order2.name})
    mo2.action_confirm()

# machines and maintenance
Equipment = env["maintenance.equipment"]
kind = env["maintenance.kind"].search([("name", "=", "Monthly service")], limit=1) or env[
    "maintenance.kind"].create({"name": "Monthly service"})
for name, serial in (("VMC-1", "VMC-2019-0412"), ("CNC Lathe-1", "CL-2021-1187"), ("Air compressor", "AC-2018-0033")):
    if not Equipment.search([("name", "=", name)]):
        eq = Equipment.create({"name": name, "serial_no": serial})
        env["maintenance.plan"].create({
            "equipment_id": eq.id, "name": f"Monthly service: {name}", "interval": 1,
            "interval_step": "month", "start_maintenance_date": today, "duration": 2,
            "maintenance_plan_horizon": 2, "planning_step": "month", "maintenance_kind_id": kind.id,
        })
env["maintenance.equipment"]._cron_generate_requests()
if not env["maintenance.request"].search_count([("maintenance_type", "=", "corrective")]):
    env["maintenance.request"].create({
        "name": "Spindle noise above 6,000 rpm", "equipment_id": Equipment.search([("name", "=", "VMC-1")]).id,
        "maintenance_type": "corrective", "priority": "2",
    })

# quality issue
NC = env["mgmtsystem.nonconformity"]
if not NC.search_count([]):
    origin = env["mgmtsystem.nonconformity.origin"].search([], limit=1) or env[
        "mgmtsystem.nonconformity.origin"].create({"name": "Internal inspection"})
    NC.create({
        "name": "3 impeller hubs: bore undersize",
        "partner_id": pumps.id, "responsible_user_id": admin.id, "manager_user_id": admin.id,
        "origin_ids": [Command.set(origin.ids)],
        "description": "Bore measured 19.97 mm on 3 of 100 pieces (spec 20 H7). Parts held for rework.",
    })

# people
Employee = env["hr.employee"]
if Employee.search_count([]) < 4:
    for name, job in (("Murugan S", "VMC operator"), ("Karthik R", "CNC lathe operator"),
                      ("Divya P", "Quality inspector"), ("Senthil K", "Maintenance technician")):
        emp = Employee.create({"name": name, "job_title": job})
        env["hr.attendance"].create({"employee_id": emp.id,
                                     "check_in": f"{today} 03:00:00", "check_out": f"{today} 11:30:00"})

# helpdesk
if "helpdesk.ticket" in env and not env["helpdesk.ticket"].search_count([]):
    env["helpdesk.ticket"].create({"name": "Delivery schedule for next 3 months",
                                   "description": "<p>Please share dispatch dates for Jan to Mar.</p>",
                                   "partner_id": pumps.id})

env.cr.commit()
print("own business:", order.name, order.invoice_ids.mapped("name"),
      env["mrp.production"].search_count([]), "MOs,",
      env["qc.inspection"].search_count([]), "inspections,",
      env["maintenance.request"].search_count([]), "maintenance requests")
