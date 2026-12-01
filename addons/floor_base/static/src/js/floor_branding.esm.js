/* Copyright 2026 NAutomation Labs Private Limited
   License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl). */
import {registry} from "@web/core/registry";

// Floor has its own help and support; drop the upstream links from the user menu
const userMenu = registry.category("user_menuitems");
for (const key of ["documentation", "support", "odoo_account", "install_pwa"]) {
    if (userMenu.contains(key)) {
        userMenu.remove(key);
    }
}
document.title = document.title.replace(/Odoo/g, "OrderShed Floor");
