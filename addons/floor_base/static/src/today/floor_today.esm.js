/* Copyright 2026 NAutomation Labs Private Limited
   License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl). */
import {Component, onWillStart, proxy, useProps} from "@odoo/owl";
import {registry} from "@web/core/registry";
import {useService} from "@web/core/utils/hooks";

/** Today: the whole factory on one page. Every figure opens the records behind it. */
export class FloorToday extends Component {
    static template = "floor_base.FloorToday";
    props = useProps();

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = proxy({data: null, busy: false});
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("floor.today", "get_overview", []);
    }

    open(item) {
        if (!item.model) {
            return;
        }
        return this.action.doAction({
            type: "ir.actions.act_window",
            name: item.label,
            res_model: item.model,
            domain: item.domain || [],
            views: [
                [false, "list"],
                [false, "form"],
            ],
            target: "current",
        });
    }

    openRecord(model, id) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    async acceptOffer(offer) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("ordershed.job.offer", "action_accept", [[offer.id]]);
            this.notification.add("Job accepted. Production order created.", {type: "success"});
            await this.load();
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("floor_today", FloorToday);
