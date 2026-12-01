# Copyright 2026 NAutomation Labs Private Limited
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).


def migrate(cr, version):
    """Rules made before drag-to-order: keep the order they were asked in."""
    cr.execute("UPDATE tier_definition SET floor_order = 10000 - sequence")
