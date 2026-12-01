// License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
// Odoo 20 port: the mock server builds thread data in _store_thread_fields.
import {
    contains,
    mailModels,
    openFormView,
    start,
    startServer,
} from "@mail/../tests/mail_test_helpers";

import {defineModels} from "@web/../tests/web_test_helpers";
import {describe, test} from "@odoo/hoot";

describe.current.tags("desktop", "mgmtsystem_nonconformity");

class MailThreadNonConformity extends mailModels.MailThread {
    _store_thread_fields(res, options = {}) {
        super._store_thread_fields(...arguments);
        if (options.request_list) {
            res.attr("non_conformity_count", 0);
        }
    }
}

defineModels({...mailModels, MailThread: MailThreadNonConformity});

test("simple chatter on a record", async () => {
    const pyEnv = await startServer();
    await start();
    const partnerId = pyEnv["res.partner"].create({name: "John Doe"});
    await openFormView("res.partner", partnerId);
    await contains(".o-mail-Chatter-topbar");
    await contains(".o_ChatterTopbar_buttonNonConformities");
});
