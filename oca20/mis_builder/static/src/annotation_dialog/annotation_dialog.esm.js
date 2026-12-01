import {useProps} from "@odoo/owl";
import { Component, proxy } from "@odoo/owl";
import {Dialog} from "@web/core/dialog/dialog";

export class AnnotationDialog extends Component {
    props = useProps();  // Owl 3: props are declared with useProps
    static components = {Dialog};
    static template = "mis_builder.AnnotationDialog";

    setup() {
        this.state = proxy({
            annotationText: this.props.annotationText,
        });
    }

    confirm() {
        this.props.confirm(this.state.annotationText);
        this.props.close();
    }

    remove() {
        this.props.remove();
        this.props.close();
    }
}
