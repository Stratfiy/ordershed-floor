# Copyright 2018 ACSONE, Camptocamp; 2020 Akretion (odoo_test_helper authors)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).
"""Loader for test-only models on Odoo 20.

odoo_test_helper (2.1.3) does not support Odoo 20: the registry API it relies on
changed. This keeps the same interface (backup_registry / update_registry /
restore_registry) on top of the Odoo 20 registry functions.
"""
from odoo.orm.model_classes import add_to_registry
from odoo.tools import OrderedSet


class FakeModelLoader:
    def __init__(self, env, __module__):
        self.env = env
        self._module_name = __module__.split(".")[2]
        self._original = {}

    def backup_registry(self):
        self._original = {
            name: {
                "bases": model._base_classes__,
                "fields": model._fields.copy(),
                "inherit_children": OrderedSet(model._inherit_children),
                "inherits_children": set(model._inherits_children),
            }
            for name, model in self.env.registry.models.items()
        }

    def update_registry(self, model_defs):
        self.env.flush_all()
        registry = self.env.registry
        names = []
        for model_def in model_defs:
            model_def._module = self._module_name
            names.append(add_to_registry(registry, model_def)._name)
        registry._setup_models__(self.env.cr, names)
        registry.init_models(self.env.cr, names, {"module": self._module_name})

    def restore_registry(self):
        self.env.flush_all()
        registry = self.env.registry
        added = [name for name in registry.models if name not in self._original]
        touched = list(added)
        for name in added:
            del registry[name]
        for name, ori in self._original.items():
            model = registry[name]
            if model._base_classes__ != ori["bases"]:
                model._base_classes__ = ori["bases"]
                touched.append(name)
            model._inherit_children = ori["inherit_children"]
            model._inherits_children = ori["inherits_children"]
        self.env.invalidate_all()
        registry._setup_models__(self.env.cr, [n for n in touched if n in registry.models] or None)
