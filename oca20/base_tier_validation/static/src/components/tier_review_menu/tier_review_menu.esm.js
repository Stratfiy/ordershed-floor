import {Component, proxy} from "@odoo/owl";
import {Dropdown} from "@web/core/dropdown/dropdown";
import {registry} from "@web/core/registry";
import {useDiscussSystray} from "@mail/utils/common/hooks";
import {useDropdownState} from "@web/core/dropdown/dropdown_hooks";
import {useService} from "@web/core/utils/hooks";

export class TierReviewMenu extends Component {
    static components = {Dropdown};
    static template = "base_tier_validation.TierReviewMenu";

    setup() {
        super.setup();
        this.reviewService = useService("tierReviewService");
        this.review = proxy(this.reviewService.state);
        this.action = useService("action");
        this.dropdown = useDropdownState();
        this.discussSystray = useDiscussSystray(this.dropdown);
        this.fetchSystrayReviewer();
    }

    fetchSystrayReviewer() {
        return this.reviewService.fetch();
    }

    availableViews() {
        return [
            [false, "list"],
            [false, "form"],
        ];
    }

    openReviewGroup(group) {
        this.dropdown.close();
        const context = {};
        const domain = [["can_review", "=", true]];
        if (group.active_field) {
            domain.push(["active", "in", [true, false]]);
        }
        const views = this.availableViews();

        this.action.doAction(
            {
                context,
                domain,
                name: group.name,
                res_model: group.model,
                search_view_id: [false],
                type: "ir.actions.act_window",
                views,
            },
            {
                clearBreadcrumbs: true,
            }
        );
    }
}

export const systrayItem = {
    Component: TierReviewMenu,
};

registry
    .category("systray")
    .add("base_tier_validation.ReviewerMenu", systrayItem, {sequence: 99});
