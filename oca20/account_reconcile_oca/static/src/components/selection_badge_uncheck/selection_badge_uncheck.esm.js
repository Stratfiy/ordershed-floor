// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
// Odoo 20 port: the badge selection field was replaced by badges fields; the
// many2one version already lets the user click the selected badge to clear it.
import {badgesMany2oneField} from "@web/views/fields/badges_many2one/badges_many2one_field";
import {registry} from "@web/core/registry";

export const FieldSelectionBadgeUncheckField = {
    ...badgesMany2oneField,
    extractProps: (fieldInfo, dynamicInfo) => ({
        ...badgesMany2oneField.extractProps(fieldInfo, dynamicInfo),
        canDeselect: true,
    }),
};
registry
    .category("fields")
    .add("selection_badge_uncheck", FieldSelectionBadgeUncheckField);
