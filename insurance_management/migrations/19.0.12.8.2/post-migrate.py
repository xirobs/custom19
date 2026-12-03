# -*- coding: utf-8 -*-
"""Hospitalizaciones (pago directo): título automático más corto, «Hospitalización · Afectado · Diagnóstico»."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"insurance_no_progress": True, "tracking_disable": True})
    claims = env["insurance.claim"].with_context(active_test=False).search([("claim_type_id.code", "=", "PD")])
    old_kind = {c.id: (c.claim_type_id.name or "") for c in claims}
    # solo los que conservan el título automático anterior (empieza con el nombre del tipo)
    claims.filtered(lambda c: not c.title or (old_kind[c.id] and c.title.startswith(old_kind[c.id] + " · ")))._fill_auto_titles()
