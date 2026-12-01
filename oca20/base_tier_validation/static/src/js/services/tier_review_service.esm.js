import {proxy} from "@odoo/owl";
import {registry} from "@web/core/registry";

/**
 * Keeps the number of reviews waiting for the current user.
 * Odoo 20 port: the counters live in this service instead of on the mail store,
 * and a bus notification triggers a recount instead of +1 / -1 arithmetic.
 */
export const tierReviewService = {
    dependencies: ["bus_service", "orm"],

    start(env, {bus_service, orm}) {
        const state = proxy({counter: 0, groups: []});

        async function fetch() {
            const groups = await orm.silent.call("res.users", "review_user_count");
            state.groups = groups;
            state.counter = groups.reduce(
                (total, group) => total + (group.pending_count || 0),
                0
            );
        }

        bus_service.subscribe("base.tier.validation/updated", () => fetch());
        bus_service.start();
        return {state, fetch};
    },
};

registry.category("services").add("tierReviewService", tierReviewService);
