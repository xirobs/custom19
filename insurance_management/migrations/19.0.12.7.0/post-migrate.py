# -*- coding: utf-8 -*-
"""Títulos descriptivos para los trámites y siniestros que ya existían, y un orden inicial en cada etapa."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"insurance_no_progress": True, "tracking_disable": True})
    for model in ("insurance.procedure", "insurance.claim"):
        records = env[model].with_context(active_test=False).search([])
        records.filtered(lambda r: not r.title)._fill_auto_titles()
        for state in set(records.mapped("state")):
            group = records.filtered(lambda r, s=state: r.state == s)
            group.insurance_resequence(group.ids)
