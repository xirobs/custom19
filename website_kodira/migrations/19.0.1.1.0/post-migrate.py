# -*- coding: utf-8 -*-
# Al actualizar desde 19.0.1.0.0: aplica teléfono del encabezado y colores de la marca.
from odoo import api, SUPERUSER_ID
from odoo.addons.website_kodira.hooks import setup_kodira


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setup_kodira(env)
