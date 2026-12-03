# -*- coding: utf-8 -*-
"""Bajas masivas con una lista (Excel/PDF): se da de baja a los asegurados que vienen en la lista,
sin crear a nadie, sin procesar dos veces a la misma persona y sin tocar a quien ya estaba de baja."""
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class RssInsuredBaja(models.Model):
    _inherit = 'rss.insured'

    baja_reason = fields.Char('Motivo de baja', tracking=True)


class RssImportBatchBaja(models.Model):
    _inherit = 'rss.import.batch'

    state = fields.Selection(selection_add=[('baja', 'Bajas aplicadas')], ondelete={'baja': 'set default'})
    baja_count = fields.Integer('Asegurados dados de baja', readonly=True, copy=False)

    def action_open_baja_wizard(self):
        self.ensure_one()
        if self.state != 'review':
            raise UserError(_('Solo se aplican bajas con una carga en revisión.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('Dar de baja a los de la lista'),
            'res_model': 'rss.import.baja.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_batch_id': self.id},
        }

    def _apply_bajas(self, date_end, reason=None):
        """Da de baja a cada persona de la lista que esté en la plataforma. Devuelve (bajas, sin aplicar)."""
        self.ensure_one()
        if self.state != 'review':
            raise UserError(_('Solo se aplican bajas con una carga en revisión.'))
        done = self.env['rss.insured']
        skipped = 0
        for line in self.line_ids.sorted('sequence'):
            insured, how = self._update_candidates(line)
            if not insured:
                reason_txt = _('varias personas posibles') if how == 'ambiguous' else _('no está en la plataforma')
                line.write({'include': False, 'message': _('No se dio de baja: %s.', reason_txt)})
                skipped += 1
                continue
            if how == 'name_only':
                # Para quitar un seguro se exige la misma fecha de nacimiento
                line.write({'include': False, 'insured_id': insured.id,
                            'message': _('No se dio de baja: %s tiene otra fecha de nacimiento en la plataforma '
                                         '(%s); revísalo y dalo de baja a mano.',
                                         insured.name, insured.birthdate and insured.birthdate.strftime('%d/%m/%Y'))})
                skipped += 1
                continue
            if insured in done:
                line.write({'include': False, 'insured_id': insured.id,
                            'message': _('Repetido en la lista: %s ya se dio de baja en otra fila.', insured.name)})
                skipped += 1
                continue
            if insured.state == 'inactive':
                line.write({'include': False, 'insured_id': insured.id,
                            'message': _('%s ya estaba de baja desde %s; no se cambió.', insured.name,
                                         insured.date_end and insured.date_end.strftime('%d/%m/%Y') or '—')})
                skipped += 1
                continue
            before = dict(insured._fields['state'].selection).get(insured.state)
            end = max(date_end, insured.date_start) if insured.date_start else date_end
            insured.sudo().write({'state': 'inactive', 'date_end': end, 'baja_reason': reason or False})
            insured.sudo().message_post(body=_('Dado de baja con la lista %(file)s (fecha %(date)s)%(why)s.',
                                               file=self.filename or self.display_name,
                                               date=end.strftime('%d/%m/%Y'),
                                               why=(': %s' % reason) if reason else ''))
            done |= insured
            line.write({'include': False, 'insured_id': insured.id,
                        'message': _('Dado de baja: %(name)s (%(group)s; antes: %(before)s).',
                                     name=insured.name, group=insured.group_id.name, before=before)})
        self.write({'state': 'baja', 'baja_count': len(done)})
        self.message_post(body=_('Lista usada para bajas: %(n)s asegurados dados de baja, %(m)s filas sin aplicar.',
                                 n=len(done), m=skipped))
        return done, skipped


class RssImportLineBajaHint(models.Model):
    _inherit = 'rss.import.line'

    def _validate(self, seen):
        """Al cargar altas, avisa si la persona «ya registrada» en realidad está de baja."""
        res = super()._validate(seen)
        for line in self.filtered(lambda l: l.duplicate_insured_id.state == 'inactive'):
            line.message = _('Ya está registrado en %(group)s, pero DE BAJA desde %(date)s: no se duplica. '
                             'Para volver a asegurarlo, reactívalo desde su ficha.',
                             group=line.duplicate_insured_id.group_id.name,
                             date=line.duplicate_insured_id.date_end and
                             line.duplicate_insured_id.date_end.strftime('%d/%m/%Y') or '—')
        return res


class RssImportBajaWizard(models.TransientModel):
    _name = 'rss.import.baja.wizard'
    _description = 'Dar de baja a los asegurados de una lista'

    batch_id = fields.Many2one('rss.import.batch', required=True, readonly=True)
    date_end = fields.Date('Fecha de baja', required=True, default=fields.Date.context_today)
    reason = fields.Char('Motivo', help='Opcional; queda en la ficha de cada asegurado.')
    line_count = fields.Integer(related='batch_id.quantity', string='Personas en la lista')

    def action_apply(self):
        self.ensure_one()
        done, skipped = self.batch_id._apply_bajas(self.date_end, self.reason)
        return {
            'type': 'ir.actions.client', 'tag': 'display_notification',
            'params': {'type': 'success' if not skipped else 'warning', 'sticky': bool(skipped),
                       'message': _('%(n)s asegurados dados de baja. %(m)s filas sin aplicar: revísalas en la carga '
                                    '(columna Observaciones).', n=len(done), m=skipped),
                       'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }


class RssBajaUploadWizard(models.TransientModel):
    """Menú «Baja de asegurados»: subir el Excel y aplicar las bajas en un solo paso."""
    _name = 'rss.baja.upload.wizard'
    _description = 'Baja de asegurados con una lista'

    file = fields.Binary('Lista (Excel o PDF)', required=True)
    filename = fields.Char()
    group_id = fields.Many2one('rss.scout.group', string='Grupo',
                               help='Déjalo vacío si el archivo trae la columna «Grupo».')
    date_end = fields.Date('Fecha de baja', required=True, default=fields.Date.context_today)
    reason = fields.Char('Motivo', help='Opcional; queda en la ficha de cada asegurado.')

    def action_apply(self):
        self.ensure_one()
        import base64
        Batch = self.env['rss.import.batch']
        batches, unmatched = Batch.create_office_batches(
            self.env['rss.scout.group'].search([]), self.filename or 'bajas.xlsx', base64.b64decode(self.file),
            default_group=self.group_id or None)
        if not batches:
            raise UserError(_('No se encontró a nadie en la lista: revisa que traiga nombre, apellidos, fecha de '
                              'nacimiento y grupo.'))
        total = skipped = 0
        for batch in batches:
            done, skip = batch._apply_bajas(self.date_end, self.reason)
            total += len(done)
            skipped += skip
        if unmatched:
            batches[:1].message_post(body=_('%s personas sin grupo reconocido no se procesaron.', len(unmatched)))
        view = self.env.ref('red_seguro_scout.rss_import_line_view_list_baja')
        return {
            'type': 'ir.actions.act_window', 'res_model': 'rss.import.line',
            'name': _('Resultado: %(n)s bajas, %(m)s filas sin aplicar', n=total, m=skipped + len(unmatched)),
            'view_mode': 'list', 'views': [(view.id, 'list')], 'target': 'current',
            'domain': [('batch_id', 'in', batches.ids)],
            'context': {'create': False, 'edit': False, 'delete': False},
        }
