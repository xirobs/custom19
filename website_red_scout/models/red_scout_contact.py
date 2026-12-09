# -*- coding: utf-8 -*-
from markupsafe import Markup

from odoo import _, api, fields, models


class RedScoutContact(models.Model):
    """Solicitud enviada desde «Quiero conocer la Red». Es para pedir información, no un registro."""
    _name = 'red.scout.contact'
    _description = 'Solicitud de información de la Red'
    _inherit = ['mail.thread']
    _order = 'create_date desc'

    name = fields.Char('Nombre', required=True, tracking=True)
    email = fields.Char('Correo', required=True)
    organization = fields.Char('Grupo u organización')
    city = fields.Char('Ciudad y país')
    participation = fields.Selection([
        ('independent', 'Grupo scout independiente'),
        ('associated', 'Grupo de una asociación'),
        ('organization', 'Asociación u organización'),
        ('other', 'Familia u otra persona interesada'),
    ], string='¿Cómo participan?')
    message = fields.Text('Mensaje')
    privacy_accepted = fields.Boolean('Aceptó el aviso de privacidad', readonly=True)
    state = fields.Selection([('new', 'Nueva'), ('answered', 'Atendida'), ('discarded', 'Descartada')],
                             string='Estado', default='new', tracking=True)

    def action_answered(self):
        self.write({'state': 'answered'})

    def action_discard(self):
        self.write({'state': 'discarded'})

    @api.model
    def _notify_partners(self):
        group = self.env.ref('website_red_scout.group_red_scout_web', raise_if_not_found=False)
        users = group.sudo().user_ids.filtered(lambda u: u.active and not u.share) if group else self.env['res.users']
        return users.partner_id

    def _announce(self):
        for rec in self:
            label = dict(rec._fields['participation'].selection).get(rec.participation, '')
            lines = [_('Correo: %s', rec.email), _('Grupo u organización: %s', rec.organization or '—'),
                     _('Ciudad y país: %s', rec.city or '—'), _('Participa como: %s', label or '—')]
            body = Markup('<p><strong>%s</strong></p><ul>%s</ul>%s') % (
                _('Nueva solicitud para conocer la Red: %s', rec.name),
                Markup('').join(Markup('<li>%s</li>') % line for line in lines),
                Markup('<p>%s</p>') % rec.message if rec.message else '')
            rec.sudo().message_post(body=body, partner_ids=rec._notify_partners().ids,
                                    subtype_xmlid='mail.mt_note')
