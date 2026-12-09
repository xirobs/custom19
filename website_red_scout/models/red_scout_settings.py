# -*- coding: utf-8 -*-
from odoo import fields, models

SEGURO_PARAM = 'website_red_scout.seguro_url'
BITACORA_PARAM = 'website_red_scout.bitacora_url'
SEGURO_DEFAULT = 'https://seguro.redscouts.services/seguro/entrar'
BITACORA_DEFAULT = 'https://grupo7.redscouts.services/web/login'


def platform_urls(env):
    get = env['ir.config_parameter'].sudo().get_param
    return {
        'seguro_url': get(SEGURO_PARAM) or SEGURO_DEFAULT,
        'bitacora_url': get(BITACORA_PARAM) or BITACORA_DEFAULT,
    }


class ResConfigSettingsRedScout(models.TransientModel):
    _inherit = 'res.config.settings'

    red_scout_seguro_url = fields.Char('Enlace a Red Seguro Scout', config_parameter=SEGURO_PARAM,
                                       default=SEGURO_DEFAULT)
    red_scout_bitacora_url = fields.Char('Enlace a Bitácora Scout', config_parameter=BITACORA_PARAM,
                                         default=BITACORA_DEFAULT)
