# Porting OCA modules to Odoo 20

Floor runs on **Odoo 20 Community**. OCA had released only a few modules for 20.0 when we started (Dec 2026), so we port the rest ourselves.

## Where modules come from

| Folder | What | How it gets there |
| --- | --- | --- |
| `third_party20/` | Modules OCA already released for 20.0 | `scripts/fetch_oca20.sh` (not committed) |
| `oca20/` | Our ports of OCA 19.0 modules (and a few 18.0 ones) | `scripts/port_to_20.py`, then hand fixes below |
| `third_party/` | OCA 19.0 sources (`src/`) and 18.0 sources (`src18/`), input to the port | `scripts/fetch_oca.sh`, `scripts/fetch_oca18.sh` (not committed) |

When OCA releases a module for 20.0, delete our port from `oca20/` and add it to `fetch_oca20.sh`.

## Running a port

```
python3 scripts/port_to_20.py --odoo <odoo 20 src> --python <odoo 20 python> manufacture/quality_control_oca
```

The script copies the 19.0 module, bumps the version, runs each of Odoo's own `upgrade_code` scripts (19.x and 20.x) one at a time, restores the licence headers the tool strips, and replaces `t-esc` with `t-out` in views.

Then: install it on a test database, run its tests, fix what is left.

A module OCA has only released for 18.0 is ported the same way with `--from 18` (run `scripts/fetch_oca18.sh` first). The tool rewrites every module on the addons path, so afterwards restore the already-ported ones with `git checkout -- oca20` and keep only the new folders.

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
| Attachments take `raw` bytes; `datas` refused by `dms` | Write `raw` |
| Binary fields hold `BinaryValue` | Read `.content`; write base64 `str`. Domains kept in a field use `fields.Json` |
| `message_process()` returns the record | Use the returned record |
| `odoo.http.root` removed | `odoo.http.session.session_store()` |
| `http.Stream.from_binary_field` removed | `env["ir.binary"]._record_to_stream(record, field)` |
| PDF library is pypdf only (no PyPDF2 names) | `mediabox`, `merge_page`, `add_page`, `.width/.height` |
| `_table_query` replaced by `_table_sql` | Return `SQL("(%s)", SQL(query))` |
| `_check_access` override deprecated (no longer used by `check_access`) | Override `_access_domain(operation)` |
| `_track_subtype` / `_track_template` renamed | `_track_log_get_default_subtype` / `_track_template_parameters` |
| `_thread_to_store` removed | `_store_thread_fields(res, request_list=...)` with `res.attr(...)` |
| `get_formview_action` removed | `get_record_default_action` |
| Portal counters: `_prepare_home_portal_values` removed, `/my/counters` takes a dict | `_prepare_portal_counter_values(counter)` returns `(model, domain, access)` |
| Hoot JS test suites are cross-module (`test_unit_desktop(modules)`) | Call with the module list; build filters with `_get_hoot_filters` |
| `hr.leave.type` merged into `hr.work.entry.type`; `hr.leave.holiday_status_id` -> `work_entry_type_id` | `payroll` reads `work_entry_type_id` |
| `resource.calendar.attendance.name` removed | Drop from data |
| `res.partner.bank.acc_number` -> `account_number` | Rename (also `sanitized_account_number`) |
| `account.move` review: default `no_review` = Odoo 19 `checked=True` | Compatibility field maps `todo`/`anomaly` to unchecked |
| `product.template.tracking` has no `"none"` value | `False` |
| A template without attributes allows one variant only | Use `product_variant_id` |
| Finished lots are generated in `button_mark_done` before `pre_button_mark_done` | `mrp_lot_number_propagation` assigns propagated serials first, opens the serials wizard for several |
| Maintenance "done" is a request state, not a stage | Set `state = "done"` |
| Currency rate dated D applies from D+1 (`name < date`) | Shift test rates one day; **note for users: enter the RBI/bank rate on the day before it should apply** |
| SQL `NOW()` compared to UTC timestamps breaks when Postgres runs in IST | `NOW() AT TIME ZONE 'UTC'` (fixed in `helpdesk_mgmt_sla` report) |
| Owl 3: `static props` / `X.props = ...` throw | `props = useProps(schema)`; extend core schemas (`kanbanRecordProps`, `listRendererProps`...) with `t.any().optional()` |
| Owl 3 migration maps `useService("action")` to an `ActionManagerPlugin` this build lacks | Keep `useService("action")` |
| Owl 3 templates need `this.` (`this.state`, `this.props`, `this.model.root`) | Fix xpaths and attribute values |
| `const {..} = owl` globals | Import from `@odoo/owl` |
| Moved JS modules: `ui_service` SIZES -> `ui_utils`; Chatter -> `@mail/chatter/web_portal_project/chatter`; badge selection -> `badges_many2one` | Update imports |
| `KanbanRecord.getRecordClasses` -> `getCardClasses` | Rename override |
| Public widgets removed | Rewrite as `Interaction` in `public.interactions` registry (`helpdesk_mgmt` ticket form) |
| Legacy `odoo.define` tours | `registry.category("web_tour.tours").add(...)` |
| Tours start at the URL passed to `start_tour` | Pass the real start page |
| Hoot step helpers: `asyncStep`/`waitForSteps` | `expect.step` / `expect.waitForSteps` |
| Char `name` fields get a "(copy)" suffix on copy by default | Set `copy=True` on identifier names (done in `mis_builder`) |
| `"<>"` domain operator removed | `"!="` |
| `res.groups.users` -> `user_ids` / `all_user_ids`; `res.users.groups_id` -> `group_ids` / `all_group_ids` | Use `all_*` where implied groups count |
| `auto_join=True` on a field | `bypass_search_access=True` |
| `<group expand="0" string="Group By">` in search views | Plain `<group>` |
| `odoo.models.NewId` removed | `not record.id` |
| Search methods get normalised operators (`= False` arrives as `in [False]`, values as `OrderedSet`) | Accept both spellings; return `NotImplemented` for the rest |
| Stored computed fields are computed lazily, at flush | A compute with side effects (`tier.review` moves the first tier to "pending") is triggered in `create()` |
| `odoo_test_helper.FakeModelLoader` does not support Odoo 20 | `base_tier_validation/tests/fake_model_loader.py`: same interface on `add_to_registry` + `_setup_models__` |
| `sale.order.line.product_uom` -> `product_uom_id`; company name must be unique | Fix test data |
| Owl 3: services no longer hang counters on `mail.store` reliably | `base_tier_validation` keeps its counters in its own service (`proxy` state) and recounts on bus notifications |
| Many2one values in record data are objects, not `[id, name]` | Read `.display_name` |
| `compile_codeobj` not re-exported | `from odoo.tools.safe_eval.evaluation import compile_codeobj` |

## Test status (1 Dec 2026)

All 48 modules (46 OCA + `mis_builder`, `mis_builder_budget`) install together on Odoo 20 and run their own test suites, including browser tests (Hoot JS suites and tours, Chrome headless with `websocket-client`): **862 of 863 passing, none skipped.**

Added on 1 Dec, ported from 18.0: `base_tier_validation` (49 tests), `purchase_tier_validation` and `sale_tier_validation` (6 tests). Their suites are run **without** `floor_approvals` installed, because that module changes the behaviour on purpose (four-eyes rule, reason on rejection). Three `base_tier_validation` tests were adjusted: on Odoo 20 the first tier is "pending" as soon as it is requested, where 18.0 only got there at the next flush. `tier.review` also stops re-notifying reviewers each time its status is recomputed.

Open: `account_reconcile_oca` JS test "Check Kanban View": the selected statement line is not highlighted in the list (the reconcile panel itself opens and works). Cosmetic; fix with the Floor UI work.

## Not ported yet

- `account_financial_report` (general ledger, trial balance, aged partner). Odoo 20 removed `account.group` in favour of parent accounts; about 107 references need a redesign. Until then, P&L and balance sheet come from MIS Builder.

## Licence

OCA modules are AGPL-3. Keep every copyright header, keep the modules' own licence, and give the source of our ports to any shop that uses them over the network (we also plan to contribute them back to OCA).
