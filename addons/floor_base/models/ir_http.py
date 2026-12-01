# Copyright 2026 NAutomation Labs Private Limited
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Product name in the web client.

The web client's own messages ("Odoo Server Error", "Odoo Session Expired",
...) are translatable terms. We serve them to the browser with the product
name replaced, in every language, instead of patching each screen.
"""

import re
from functools import lru_cache

import polib

from odoo import api, models
from odoo.tools.misc import file_path
from odoo.tools.translate import JAVASCRIPT_TRANSLATION_COMMENT

PRODUCT = "Floor"
_UPSTREAM = re.compile(r"\bOdoo(Bot)?\b")


def rebrand(text):
    return _UPSTREAM.sub(PRODUCT, text)


@lru_cache(maxsize=None)
def _web_terms_naming_upstream(module):
    """Source terms of ``module`` used by the web client that name the upstream product."""
    try:
        pot = polib.pofile(file_path(f"{module}/i18n/{module}.pot"))
    except (FileNotFoundError, OSError, ValueError):
        return ()
    return tuple(
        entry.msgid
        for entry in pot
        if _UPSTREAM.search(entry.msgid)
        and JAVASCRIPT_TRANSLATION_COMMENT in (entry.comment or "")
    )


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    @api.model
    def _get_translations_for_webclient(self, modules, lang):
        per_module, lang_params = super()._get_translations_for_webclient(modules, lang)
        result = {}
        for module, data in per_module.items():
            messages = {m["id"]: m["string"] for m in data.get("messages", ())}
            for source in _web_terms_naming_upstream(module):
                messages.setdefault(source, source)
            if not any(_UPSTREAM.search(value) for value in messages.values()):
                result[module] = data
                continue
            result[module] = {
                **data,
                "messages": tuple(
                    {"id": source, "string": rebrand(value)}
                    for source, value in messages.items()
                ),
            }
        return result, lang_params
