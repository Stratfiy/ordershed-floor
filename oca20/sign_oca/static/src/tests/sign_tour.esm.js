/* Copyright 2025 Kencove - Mohamed Alkobrosli
   License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl). */
// Odoo 20 port: tours are registered in the "web_tour.tours" registry.
import {registry} from "@web/core/registry";

registry.category("web_tour.tours").add("test_sign_tour", {
    url: "/my",
    steps: () => [{trigger: "a:contains('Signature Requests')", run: "click"}],
});

registry.category("web_tour.tours").add("test_sign_doc_tour", {
    url: "/my/sign_requests",
    steps: () => [{trigger: "td a", run: "click"}],
});
