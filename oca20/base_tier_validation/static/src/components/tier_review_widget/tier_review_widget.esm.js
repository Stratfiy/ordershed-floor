import {Component, proxy, useProps} from "@odoo/owl";
import {registry} from "@web/core/registry";
import {standardFieldProps} from "@web/views/fields/standard_field_props";
import {useService} from "@web/core/utils/hooks";

export class ReviewsTable extends Component {
    static template = "base_tier_validation.Collapse";
    props = useProps({...standardFieldProps});

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.state = proxy({
            collapse: false,
        });
    }

    _getReviewData() {
        const records = this.props.record.data.review_ids.records;
        return records.map((record) => record.data);
    }

    /**
     * Many2one values are objects in Odoo 20 ([id, name] pairs before).
     * @param {Object|Array|Boolean} value
     * @returns {String}
     */
    m2oName(value) {
        if (Array.isArray(value)) {
            return value[1] || "";
        }
        return (value && value.display_name) || "";
    }

    onToggleCollapse(ev) {
        const panelHeading = ev.currentTarget.closest(".panel-heading");
        const collapseDiv = panelHeading.nextElementSibling.matches("div#collapse1")
            ? panelHeading.nextElementSibling
            : null;
        if (!collapseDiv) return;
        if (this.state.collapse) {
            collapseDiv.style.display = "none";
        } else {
            collapseDiv.style.display = "block";
        }
        this.state.collapse = !this.state.collapse;
    }
}

export const reviewsTableComponent = {
    component: ReviewsTable,
    supportedTypes: ["one2many"],
    relatedFields: [
        {name: "id", type: "integer"},
        {name: "sequence", type: "integer"},
        {name: "name", type: "char"},
        {name: "display_status", type: "char"},
        {name: "todo_by", type: "char"},
        {name: "status", type: "char"},
        {name: "reviewed_formated_date", type: "char"},
        {name: "comment", type: "char"},
        {name: "requested_by", type: "many2one", relation: "res.users"},
        {name: "done_by", type: "many2one", relation: "res.users"},
    ],
};

registry.category("fields").add("form.tier_validation", reviewsTableComponent);
