# -*- coding: utf-8 -*-
"""Números de Seguros Monterrey New York Life para el botón «Llamar a la aseguradora»."""

from odoo import SUPERUSER_ID, api

NUMBERS = {
    "contact_agent_phone": "800 505 4000",   # Agentel
    "contact_gmm_phone": "800 906 2100",     # Gastos Médicos
    "contact_whatsapp": "55 3722 0991",      # Trámites WhatsApp
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Company = env["insurance.company"].with_context(active_test=False)
    companies = env.ref("insurance_management.company_monterrey", raise_if_not_found=False) or Company.browse()
    companies |= Company.search(["|", ("code", "=ilike", "SMNYL"), ("name", "ilike", "monterrey")])
    for company in companies:
        company.write({k: v for k, v in NUMBERS.items() if not company[k]})
