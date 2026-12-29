/* Copyright 2026 NAutomation Labs Private Limited
   License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl). */
import {Component, markup, onMounted, onWillUnmount, proxy, useProps} from "@odoo/owl";
import {registry} from "@web/core/registry";
import {user} from "@web/core/user";
import {patch} from "@web/core/utils/patch";
import {useService} from "@web/core/utils/hooks";
import {NavBar} from "@web/webclient/navbar/navbar";
import {WebClient} from "@web/webclient/webclient";

// Line icons drawn for Floor (24 x 24, stroke only) so every app tile looks like one family.
const ICONS = {
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
    check: '<circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.8 2.8L16.2 9.5"/>',
    chat: '<path d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H11l-4.5 4v-4A2.5 2.5 0 0 1 4 13.5v-7Z"/><path d="M8.5 9h7M8.5 12h4.5"/>',
    calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/><path d="M8 14h2M14 14h2M8 17h2"/>',
    list: '<path d="m4 6.5 1.5 1.5L8 5.5M4 12.5 5.5 14 8 11.5M4 18.5 5.5 20 8 17.5"/><path d="M11.5 7H20M11.5 13H20M11.5 19H20"/>',
    lifebuoy: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.5"/><path d="m5.7 5.7 3.8 3.8M14.5 14.5l3.8 3.8M18.3 5.7l-3.8 3.8M9.5 14.5l-3.8 3.8"/>',
    pen: '<path d="M4 20l1-4.5L16.5 4a2.1 2.1 0 0 1 3 0l.5.5a2.1 2.1 0 0 1 0 3L8.5 19 4 20Z"/><path d="m14.5 6 3.5 3.5M12 20h8"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
    funnel: '<path d="M3.5 5h17l-6.5 8v5.5l-4 2V13L3.5 5Z"/>',
    trend: '<path d="M3.5 17 9 11.5l4 4L20.5 8"/><path d="M15 8h5.5v5.5"/>',
    bars: '<path d="M4 20.5h16"/><rect x="5.5" y="11" width="3.2" height="6.5" rx="1"/><rect x="10.4" y="6" width="3.2" height="11.5" rx="1"/><rect x="15.3" y="13" width="3.2" height="4.5" rx="1"/>',
    receipt: '<path d="M6 3h12v18l-2.4-1.6L13.2 21 12 20.2 10.8 21l-2.4-1.6L6 21V3Z"/><path d="M9 8h6M9 11.5h6M9 15h3.5"/>',
    kanban: '<rect x="3.5" y="4" width="17" height="16" rx="2.5"/><path d="M9.2 4v16M14.8 4v16"/><path d="M5.6 8h1.6M11.2 8h1.6M16.8 8h1.6M5.6 11h1.6M11.2 11h1.6"/>',
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5v-15Z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 21H20v-3M8.5 7.5h7M8.5 11h5"/>',
    bag: '<path d="M5 8h14l1 12.5H4L5 8Z"/><path d="M8.5 10.5V7a3.5 3.5 0 0 1 7 0v3.5"/>',
    box: '<path d="M12 3 20 7v10l-8 4-8-4V7l8-4Z"/><path d="m4 7 8 4 8-4M12 11v10M8 5l8 4"/>',
    factory: '<path d="M3.5 20.5V10l5.5 3.5V10l5.5 3.5V5h5v15.5h-16Z"/><path d="M7.5 17h2M12.5 17h2"/>',
    wrench: '<path d="M14.5 6.5a4 4 0 0 0-5.3 5.2L3.5 17.4a1.6 1.6 0 0 0 0 2.3l.8.8a1.6 1.6 0 0 0 2.3 0l5.7-5.7A4 4 0 0 0 17.5 9.5L15 12l-3-3 2.5-2.5Z"/>',
    users: '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M15.5 5.2a3.5 3.5 0 0 1 0 6.6M17.5 14.2a6.5 6.5 0 0 1 4 5.8"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.3 2"/>',
    userplus: '<circle cx="10" cy="8" r="4"/><path d="M2.5 20.5a7.5 7.5 0 0 1 13.5-4.5"/><path d="M19 14v6M16 17h6"/>',
    leave: '<path d="M3.5 20.5h17"/><path d="M12 20.5V11"/><path d="M4 11a8 8 0 0 1 16 0H4Z"/><path d="M12 3v1"/>',
    repeat: '<path d="M4 11V9.5A3.5 3.5 0 0 1 7.5 6H19"/><path d="m16 3 3 3-3 3"/><path d="M20 13v1.5a3.5 3.5 0 0 1-3.5 3.5H5"/><path d="m8 21-3-3 3-3"/>',
    grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.5"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="17" r="2"/>',
    shield: '<path d="M12 3 19.5 6v5.5c0 4.5-3 8-7.5 9.5-4.5-1.5-7.5-5-7.5-9.5V6L12 3Z"/><path d="m8.8 12 2.3 2.3 4.2-4.5"/>',
    cube: '<path d="M4 6.5 12 3l8 3.5v5L12 15l-8-3.5v-5Z"/><path d="m4 11.5 8 3.5 8-3.5V17l-8 4-8-4v-5.5Z"/>',
    globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3Z"/>',
    truck: '<path d="M2.5 6.5h11v10h-11v-10ZM13.5 10h4l3.5 3.5v3h-7.5V10Z"/><circle cx="7" cy="17.5" r="2"/><circle cx="17" cy="17.5" r="2"/>',
    till: '<rect x="3.5" y="12" width="17" height="8.5" rx="2"/><path d="M6.5 12 8 4.5h8l1.5 7.5M10 8h4M8 16h8"/>',
    mail: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="m3.5 7.5 8.5 6 8.5-6"/>',
    megaphone: '<path d="M4 10v4a1.5 1.5 0 0 0 1.5 1.5H8l8 4.5V4L8 8.5H5.5A1.5 1.5 0 0 0 4 10Z"/><path d="M19 9.5a3.5 3.5 0 0 1 0 5M8 15.5l1 5h2.5"/>',
    gauge: '<path d="M4.5 18a9 9 0 1 1 15 0"/><path d="m12 13.5 4-4.5"/><circle cx="12" cy="13.5" r="1.4"/>',
    decibyl: '<path d="M13.6 5.2a7 7 0 1 1-3.2 0"/><circle cx="12" cy="12" r="2.2"/>',
    flask: '<path d="M9.5 3h5M10.5 3v6L5 18.5A1.7 1.7 0 0 0 6.5 21h11a1.7 1.7 0 0 0 1.5-2.5L13.5 9V3"/><path d="M7.8 15h8.4"/>',
};
const SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">';
// [test on "xmlid name", icon, tint]; first match wins
const RULES = [
    [/floor_today|\btoday\b/, "sun", "amber"],
    [/ordershed_vendor/, "factory", "blue"],
    [/ordershed_control/, "gauge", "blue"],
    [/approval/, "check", "green"],
    [/akbar/, "decibyl", "blue"],
    [/ordershed/, "cube", "blue"],
    [/floor_social|social/, "megaphone", "rose"],
    [/floor_blog|\bblog\b/, "pen", "violet"],
    [/discuss|messages|\bmail\b/, "chat", "violet"],
    [/website|ecommerce|portal/, "globe", "blue"],
    [/point_of_sale|\bpos/, "till", "rose"],
    [/fleet|delivery|fieldservice/, "truck", "teal"],
    [/mass_mailing|email|sms/, "mail", "amber"],
    [/repair/, "wrench", "amber"],
    [/payment|expense/, "receipt", "green"],
    [/todo|to-do/, "list", "teal"],
    [/calendar/, "calendar", "rose"],
    [/helpdesk|support/, "lifebuoy", "rose"],
    [/\bsign/, "pen", "violet"],
    [/contacts/, "user", "teal"],
    [/crm|enquir/, "funnel", "blue"],
    [/subscription|contract/, "repeat", "teal"],
    [/purchase/, "bag", "amber"],
    [/\bsale/, "trend", "green"],
    [/dashboard|report|mis_builder/, "bars", "blue"],
    [/account|invoic/, "receipt", "violet"],
    [/project/, "kanban", "blue"],
    [/knowledge|document/, "book", "amber"],
    [/stock|inventory/, "box", "teal"],
    [/mrp|production|manufactur/, "factory", "slate"],
    [/quality_control|inspection/, "flask", "green"],
    [/mgmtsystem|quality/, "shield", "rose"],
    [/maintenance|machine/, "wrench", "slate"],
    [/recruit/, "userplus", "violet"],
    [/attendance/, "clock", "green"],
    [/holiday|time off|leave/, "leave", "amber"],
    [/\bhr\b|hr\.|employee|people/, "users", "blue"],
    [/menu_management|\bapps\b/, "grid", "slate"],
    [/administration|settings/, "sliders", "slate"],
];

export function lookFor(text) {
    text = text.toLowerCase();
    const rule = RULES.find(([test]) => test.test(text));
    const [, icon, tint] = rule || [null, "grid", "slate"];
    return {icon: markup(`${SVG}${ICONS[icon]}</svg>`), tint};
}

function look(app) {
    return lookFor(`${app.xmlid || ""} ${app.name || ""}`);
}

/** Home: every app as a tile. Typing filters, Enter opens the first match. */
export class FloorHome extends Component {
    static template = "floor_base.FloorHome";
    props = useProps();

    setup() {
        this.menu = useService("menu");
        this.state = proxy({query: ""});
        const hour = new Date().getHours();
        const part = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
        const first = (user.name || "").trim().split(/\s+/)[0];
        this.greeting = first ? `${part}, ${first}` : part;
        this.company = user.activeCompany?.name || "";
        this.today = new Date().toLocaleDateString(undefined, {weekday: "long", day: "numeric", month: "long"});
        onMounted(() => document.body.classList.add("o_floor_at_home"));
        onWillUnmount(() => document.body.classList.remove("o_floor_at_home"));
    }

    get apps() {
        const query = this.state.query.trim().toLowerCase();
        return this.menu
            .getApps()
            .filter((app) => app.actionID && (!query || app.name.toLowerCase().includes(query)))
            .map((app) => ({app, ...look(app)}));
    }

    onInput(ev) {
        this.state.query = ev.target.value;
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && this.apps.length) {
            this.open(this.apps[0].app);
        } else if (ev.key === "Escape") {
            this.state.query = "";
            ev.target.value = "";
        }
    }

    open(app) {
        return this.menu.selectMenu(app);
    }
}

registry.category("actions").add("floor_home", FloorHome);

const goHome = (action) => action.doAction("floor_home", {clearBreadcrumbs: true});

// Signing in, or opening Floor with no page in the address, lands on the home screen
patch(WebClient.prototype, {
    _loadDefaultApp() {
        return goHome(this.actionService);
    },
});

// The grid button in the top bar goes home instead of dropping down a list of names
patch(NavBar.prototype, {
    floorHome() {
        return goHome(this.actionService);
    },
});
