# Seed a demo machine shop in OrderShed Floor and run one OrderShed job end to end.
# Run inside `odoo-bin shell -d <db>`:  exec(open("scripts/demo_shop.py").read())
# The shop, people and parts are invented for demos.
from datetime import date, timedelta

from odoo import Command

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
admin.write({"name": "Shop Owner", "password": "floor-demo", "tour_enabled": False})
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
    cover.production_id.action_start()
# Job 3: counter sent
bracket = jobs[2]
if bracket.state == "offered":
    bracket.write({"counter_price": 1050, "counter_note": "SS304 plate price went up this month."})
    bracket.action_counter()

env.cr.commit()
for job in jobs:
    job.invalidate_recordset()
    print(job.name, job.part_name, job.state, job.stage, job.progress)
