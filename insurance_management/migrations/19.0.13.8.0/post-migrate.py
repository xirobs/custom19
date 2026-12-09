# -*- coding: utf-8 -*-
"""Marca «CRM de seguros» en las etapas que hoy se ven en el portal o en el tablero de seguros de la plataforma,
para que desde ahora ambos muestren las mismas columnas."""

from odoo import SUPERUSER_ID, api

XMLIDS = [
    "insurance_management.crm_stage_first_meeting",
    "insurance_management.crm_stage_closing_meeting",
    "insurance_management.crm_stage_followup",
    "insurance_management.crm_stage_won",
    "insurance_management.crm_stage_lost_publicity",
]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Stage = env["crm.stage"].sudo()
    leads = env["crm.lead"].sudo().with_context(active_test=False).search(
        [("is_insurance_opportunity", "=", True), ("type", "=", "opportunity")])
    teams = leads.mapped("team_id")
    domain = [("team_ids", "=", False)]
    if teams:
        domain = ["|", ("team_ids", "=", False), ("team_ids", "in", teams.ids)]
    stages = Stage.search(domain) | leads.mapped("stage_id")
    for xmlid in XMLIDS:
        rec = env.ref(xmlid, raise_if_not_found=False)
        if rec:
            stages |= rec
    stages.write({"insurance_stage": True})
