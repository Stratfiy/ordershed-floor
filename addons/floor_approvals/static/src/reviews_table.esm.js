/* Copyright 2026 NAutomation Labs Private Limited
 * License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */
import {ReviewsTable} from "@base_tier_validation/components/tier_review_widget/tier_review_widget.esm";
import {patch} from "@web/core/utils/patch";

// The approval steps are open by default; the heading folds and unfolds them.
patch(ReviewsTable.prototype, {
    onToggleCollapse() {
        this.state.collapse = !this.state.collapse;
    },
});
