# -*- coding: utf-8 -*-
"""19.0.3.35.0: precios sin redondeo y términos de pago 50/50 por defecto."""


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    leads = env["crm.lead"].with_context(active_test=False).search([])
    # Recalcula precios guardados con el redondeo anterior (y todo lo que depende de ellos).
    leads.modified(["unit_cost", "units", "quantity"])
    env.flush_all()
    term = env.ref("crm_extended_3D.payment_term_creart_50_50", raise_if_not_found=False)
    if term:
        leads.filtered(lambda l: not l.payment_term_id).write({"payment_term_id": term.id})
