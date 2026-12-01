import {t, useProps} from "@odoo/owl";
import {kanbanRecordProps} from "@web/views/kanban/kanban_record";
import {KanbanRecord} from "@web/views/kanban/kanban_record";

export class ReconcileKanbanRecord extends KanbanRecord {
    props = useProps({...kanbanRecordProps, selectedRecordId: t.any().optional()});  // Owl 3: props are declared with useProps
    getCardClasses() {
        // Odoo 20: getRecordClasses was renamed getCardClasses
        var result = super.getCardClasses();
        if (this.props.selectedRecordId === this.props.record.resId) {
            result += " o_kanban_record_reconcile_oca_selected";
        }
        return result;
    }
}
