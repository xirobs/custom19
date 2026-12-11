# -*- coding: utf-8 -*-
# Al actualizar: aplica menús (Historias de éxito), teléfono y colores de la marca.
from odoo import api, SUPERUSER_ID
from odoo.addons.website_kodira.hooks import setup_kodira


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    setup_kodira(env)
