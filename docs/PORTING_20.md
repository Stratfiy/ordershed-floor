# Porting OCA modules to Odoo 20

Floor runs on **Odoo 20 Community**. OCA had released only a few modules for 20.0 when we started (Dec 2026), so we port the rest ourselves.

## Where modules come from

| Folder | What | How it gets there |
| --- | --- | --- |
| `third_party20/` | Modules OCA already released for 20.0 | `scripts/fetch_oca20.sh` (not committed) |
| `oca20/` | Our ports of OCA 19.0 modules | `scripts/port_to_20.py`, then hand fixes below |
| `third_party/` | OCA 19.0 sources, input to the port | `scripts/fetch_oca.sh` (not committed) |

When OCA releases a module for 20.0, delete our port from `oca20/` and add it to `fetch_oca20.sh`.

## Running a port

```
python3 scripts/port_to_20.py --odoo <odoo 20 src> --python <odoo 20 python> manufacture/quality_control_oca
```

The script copies the 19.0 module, bumps the version, runs each of Odoo's own `upgrade_code` scripts (19.x and 20.x) one at a time, restores the licence headers the tool strips, and replaces `t-esc` with `t-out` in views.

Then: install it on a test database, run its tests, fix what is left.

## Odoo 20 changes we hit, and the fix

| Odoo 20 change | Fix |
| --- | --- |
| `ir.model.access` + `ir.rule` replaced by `ir.access` | Automatic (`upgrade_code` 19.4-00-ir-access) |
| `t-esc` forbidden in view arch | `t-out` (script) |
| `report_file` removed from `ir.actions.report` | Delete the field |
| `product.product_variant_easy_edit_view` removed | Drop the inheriting view |
| `mail.thread.cc` removed | `helpdesk_mgmt` ships a copy of the 19.0 mixin (LGPL) |
| `account.move.checked` replaced by `review_state` | `account_statement_base` adds a stored compatibility field `checked` |
| `odoo.tools.Query` moved, new signature | `from odoo.orm.query import Query`; `Query(model)` |
| `odoo.tools.sql.pg_varchar` removed | `("varchar", "varchar")` |
| `odoo.api.Self` removed | `from typing import Self` |
| `mrp.bom.product_uom_id` -> `uom_id`; `uom.rounding` removed | `uom_id.compare(value, 1)` |
| `mrp.bom.consumption` removed | Drop the tracking override |
| `maintenance.request.request_date` removed | `maintenance_plan` re-adds the field |
| `maintenance.stage.done` removed | Use `maintenance.request.state` |
| Calendar view `date_delay` removed | `date_stop` |
| Workorder form has no button box | Add one at the top of the sheet |
| Portal home cards are `portal.entry` records | Replace the template with a data record |
| `ir.config_parameter.get_param/set_param` removed | Typed `get_bool/get_str/set_bool/...` |
| `Query.order` takes SQL, not `.code` | Pass the `SQL` object |
| `resource.calendar.tz` removed | Use the employee's timezone |
| `resource.mixin.list_leaves()` removed | `payroll` adds `hr.employee.list_leaves()` with 19.0 behaviour |
| `maintenance.request.user_id` -> `user_ids`; `instruction_type/pdf/google_slide` removed | Write `user_ids`; `maintenance_plan` re-adds the instruction fields |
| `ir.rule._compute_domain` gone | Non-sudo `search()` already applies access domains |
| `pricelist.item.compute_price='formula'` removed | `discount` (0% = base price) in tests |
| Test helpers renamed (`DISABLED_MAIL_CREATE_CONTEXT`, `HootCommon`, `odoo.tests.reports`, `self.csrf_token()`) | Update imports |
| Test models inheriting `res.users` clash with other modules' many2many tables | Make the test model standalone |
| Tests run as a low-rights test user | Set `_test_user_groups` on test classes, or `_test_user_groups = ()` to keep the superuser as in 19.0 |
| Uninstall detected by registry, not context flag | Tests set `registry.uninstalling_modules` |

## Test status (1 Dec 2026)

All 43 modules install together on Odoo 20. Their own test suites: 397 of 447 passing on the last full run, before the latest maintenance/payroll fixes. Remaining failures are listed by `scripts` runs in the test log; main open items: `account_reconcile_oca` (13), `mrp_attachment_mgmt` (5), `helpdesk_mgmt` (4), `contract` (4), payroll leave-type tests that need `hr_holidays` (2).

## Not ported yet

- `account_financial_report` (general ledger, trial balance, aged partner). Odoo 20 removed `account.group` in favour of parent accounts; about 107 references need a redesign. Until then, P&L and balance sheet come from MIS Builder.

## Licence

OCA modules are AGPL-3. Keep every copyright header, keep the modules' own licence, and give the source of our ports to any shop that uses them over the network (we also plan to contribute them back to OCA).
