# -*- coding: utf-8 -*-
from collections import OrderedDict

from odoo import api, fields, models


class RedScoutDirectory(models.Model):
    """Directorio público de la Red: solo número, nombre, entidad y país. Sin datos personales."""
    _name = 'red.scout.directory'
    _description = 'Directorio público de la Red'
    _order = 'sequence, number, name'

    sequence = fields.Integer(default=100, help='Orden de la entidad y del grupo en la página.')
    kind = fields.Selection([('group', 'Grupo'), ('organization', 'Organización')], string='Tipo',
                            required=True, default='group')
    number = fields.Char('Número', help='Número del grupo. Las organizaciones no llevan número.')
    name = fields.Char('Nombre', required=True)
    region = fields.Char('Estado / entidad', help='Estado o entidad donde se agrupa en el directorio. '
                                                  'Para otros países, el nombre del país.')
    country = fields.Char('País', default='México', required=True)
    published = fields.Boolean('Publicado', default=True)
    active = fields.Boolean(default=True)

    @api.model
    def _public_directory(self):
        """Datos para la página: entidades con sus grupos, organizaciones y totales."""
        rows = self.sudo().search([('published', '=', True)])
        groups = rows.filtered(lambda r: r.kind == 'group')
        regions = OrderedDict()
        for row in groups:
            regions.setdefault(row.region or row.country, []).append(row)
        for key in regions:
            regions[key].sort(key=lambda r: (int(r.number) if (r.number or '').isdigit() else 9999, r.name))
        mexico = {g.region for g in groups if g.country == 'México' and g.region}
        return {
            'regions': list(regions.items()),
            'organizations': rows.filtered(lambda r: r.kind == 'organization'),
            'group_count': len(groups),
            'state_count': len(mexico),
            'country_count': len(set(groups.mapped('country'))),
        }
