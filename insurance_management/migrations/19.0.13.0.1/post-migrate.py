# -*- coding: utf-8 -*-
"""Trámites: rehabilitaciones en su propio tablero, tipos retirados y título = «¿Qué trámite es?»."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {"insurance_no_progress": True, "tracking_disable": True,
                                             "active_test": False})
    rehab = env.ref("insurance_management.procedure_type_rehab", raise_if_not_found=False)
    if rehab:
        rehab.is_rehab = True
    for xid in ("procedure_type_maternity", "procedure_type_maturity"):
        ptype = env.ref("insurance_management.%s" % xid, raise_if_not_found=False)
        if ptype:
            ptype.active = False  # los registros que ya existen conservan su tipo
    procs = env["insurance.procedure"].search([])
    procs._fill_auto_titles()

    # ícono nuevo de la app (el menú guarda una copia de la imagen)
    import base64
    from odoo.tools import file_open
    menu = env.ref("insurance_management.menu_insurance_root", raise_if_not_found=False)
    if menu:
        with file_open("insurance_management/static/description/icon.png", "rb") as fh:
            menu.web_icon_data = base64.b64encode(fh.read())
