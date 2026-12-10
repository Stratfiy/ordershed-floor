/* Copyright 2026 NAutomation Labs Private Limited
   License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl). */
import {Component, useProps} from "@odoo/owl";
import {registry} from "@web/core/registry";
import {standardFieldProps} from "@web/views/fields/standard_field_props";
import {lookFor} from "./floor_home.esm";

/** Apps list: each app shows the same Floor tile it has on the home screen. */
export class FloorAppIcon extends Component {
    static template = "floor_base.FloorAppIcon";
    props = useProps({...standardFieldProps});

    get look() {
        const data = this.props.record.data;
        return lookFor(`${data.name || ""} ${data.shortdesc || ""}`);
    }
}

registry.category("fields").add("floor_app_icon", {component: FloorAppIcon});
