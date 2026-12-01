# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.web.controllers.webmanifest import WebManifest


class FloorWebManifest(WebManifest):
    def _get_webmanifest(self):
        """Installed-app name, colours and icon when Floor is added to a phone's home screen."""
        manifest = super()._get_webmanifest()
        if manifest.get("name") == "Odoo":
            manifest["name"] = "OrderShed Floor"
        manifest.update(
            {
                "short_name": "Floor",
                "background_color": "#1D4F73",
                "theme_color": "#1D4F73",
                "icons": [
                    {
                        "src": f"/floor_base/static/src/img/floor-icon-{size}.png",
                        "sizes": size,
                        "type": "image/png",
                    }
                    for size in ("192x192", "512x512")
                ],
            }
        )
        return manifest
