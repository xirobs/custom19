# -*- coding: utf-8 -*-
from datetime import date

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.rss_certificate import RssCertificateBatch
from ..models.rss_certificate_missing import split_certificate_name
from .test_group_portal import _RssPortalCommon, _pdf


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestCertificateMissingAndFuzzy(_RssPortalCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()
        # Captura con error y apellidos repetidos, como en los registros reales
        cls.typo = cls.env['rss.insured'].create({
            'group_id': cls.g7.id, 'first_name': 'Ana Laura Herrea Gonzalez', 'last_name_father': 'Herrera',
            'last_name_mother': 'Gonzalez', 'birthdate': date(1991, 12, 31), 'sex': 'female'})

    def test_01_split_name(self):
        self.assertEqual(split_certificate_name('LOPEZ MALAGON DANIELA PAULETTE'),
                         ('LOPEZ', 'MALAGON', 'DANIELA', 'PAULETTE'))
        self.assertEqual(split_certificate_name('CRUZ FUENTES DARIEL'), ('CRUZ', 'FUENTES', 'DARIEL', False))
        self.assertEqual(split_certificate_name('SOTO ANA'), ('SOTO', False, 'ANA', False))

    def test_02_fuzzy(self):
        fuzzy = [(1, {'ana', 'laura', 'herrea', 'gonzalez'}), (2, {'maria', 'fernanda', 'vasquez', 'galindooo'}),
                 (3, {'pedro', 'lopez', 'soto'})]
        self.assertEqual(RssCertificateBatch._fuzzy_match('herrera gonzalez ana laura', fuzzy), [1])
        self.assertEqual(RssCertificateBatch._fuzzy_match('vazquez galindo maria fernanda', fuzzy), [2])
        self.assertEqual(RssCertificateBatch._fuzzy_match('lopez malagon daniela paulette', fuzzy), [],
                         'Quien no está registrado no se pega a otro')

    def test_03_typo_matched_and_missing_created(self):
        pdf = _pdf([
            ['CERTIFICADO INDIVIDUAL No. AP-0101', 'Asegurado: HERRERA GONZALEZ ANA LAURA',
             'Fecha de nacimiento: 31/12/1991'],
            ['CERTIFICADO INDIVIDUAL No. AP-0102', 'Asegurado: LOPEZ MALAGON DANIELA PAULETTE',
             'Fecha de nacimiento: 25/09/2019'],
        ])
        att = self.env['ir.attachment'].create({'name': 'c.pdf', 'raw': pdf, 'mimetype': 'application/pdf'})
        batch = self.env['rss.certificate.batch'].create({'file_ids': [Command.set(att.ids)]})
        batch.action_read()
        lines = batch.line_ids.sorted('page_from')
        self.assertEqual(lines[0].insured_id, self.typo, 'Tolera el error de captura')
        self.assertEqual(lines[1].status, 'unmatched')
        self.assertEqual(lines[1].new_sex, 'female')
        # (En el formato AP Colectivo la fecha se lee del recuadro; aquí se captura como en la revisión)
        lines[1].new_group_id = self.g7
        if not lines[1].birthdate_read:
            with self.assertRaises(UserError):
                lines[1].action_create_missing_lines()
            lines[1].birthdate_read = date(2019, 9, 25)
        lines[1].new_group_id = False
        batch.action_attach()
        self.assertTrue(self.typo.certificate_attachment_id)
        action = batch.action_open_unmatched()
        pending = self.env['rss.certificate.line'].search(action['domain'])
        self.assertEqual(pending, lines[1])
        pending.new_group_id = self.g7
        pending.action_create_missing_lines()
        new = lines[1].insured_id
        self.assertTrue(new)
        self.assertEqual((new.first_name, new.second_name, new.last_name_father, new.last_name_mother),
                         ('Daniela', 'Paulette', 'Lopez', 'Malagon'))
        self.assertEqual(new.group_id, self.g7)
        self.assertEqual(new.state, 'active')
        self.assertEqual(new.section, 'manada')
        self.assertTrue(new.certificate_attachment_id)
        self.assertEqual(batch.state, 'done')

    def test_04_duplicate_does_not_block_others(self):
        pdf = _pdf([
            ['CERTIFICADO INDIVIDUAL No. AP-0201', 'Asegurado: GARCIA LOPEZ MARIA FERNANDA'],
            ['CERTIFICADO INDIVIDUAL No. AP-0202', 'Asegurado: GARCIA LOPEZ MARIA FERNANDA'],
            ['CERTIFICADO INDIVIDUAL No. AP-0203', 'Asegurado: JOSE LUIS DE LA CRUZ RAMOS'],
        ])
        att = self.env['ir.attachment'].create({'name': 'd.pdf', 'raw': pdf, 'mimetype': 'application/pdf'})
        batch = self.env['rss.certificate.batch'].create({'file_ids': [Command.set(att.ids)]})
        batch.action_read()
        batch.action_attach()
        self.assertTrue(self.jose.certificate_attachment_id, 'Los demás sí se anexan')
        self.assertFalse(self.maria.certificate_attachment_id, 'La repetida queda para revisión')


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestCredentialCycle(TransactionCase):

    def test_cycle_19_aug(self):
        from ..models.rss_credential import credential_cycle
        self.assertEqual(credential_cycle(self.env, date(2026, 11, 9)), (date(2026, 8, 19), date(2027, 8, 19)))
        self.assertEqual(credential_cycle(self.env, date(2026, 8, 19)), (date(2026, 8, 19), date(2027, 8, 19)))
        self.assertEqual(credential_cycle(self.env, date(2026, 8, 18)), (date(2025, 8, 19), date(2026, 8, 19)))
        group = self.env['rss.scout.group'].create({'name': 'Grupo Ciclo', 'number': 77})
        rec = self.env['rss.insured'].create({'group_id': group.id, 'first_name': 'Ana', 'last_name_father': 'Ciclo',
                                              'birthdate': date(2015, 1, 1), 'sex': 'female'})
        vals = rec._credential_values()
        start, end = credential_cycle(self.env)
        self.assertEqual((vals['start'], vals['end']), (start.strftime('%d/%m/%Y'), end.strftime('%d/%m/%Y')))


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestCertificateManualUpload(_RssPortalCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_upload_from_form(self):
        import base64
        pdf = _pdf([['CERTIFICADO INDIVIDUAL No. AP-0909', 'Asegurado: GARCIA LOPEZ MARIA FERNANDA']])
        self.assertFalse(self.maria.has_certificate)
        self.maria.write({'certificate_upload': base64.b64encode(pdf), 'certificate_upload_name': 'Cert 909.pdf'})
        self.assertTrue(self.maria.has_certificate)
        self.assertEqual(self.maria.certificate_attachment_id.name, 'Cert 909.pdf')
        self.assertEqual(self.maria.certificate_attachment_id.raw, pdf)
        with self.assertRaises(UserError):
            self.jose.write({'certificate_upload': base64.b64encode(b'no es pdf'), 'certificate_upload_name': 'x.jpg'})


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestImportUpdateExisting(_RssPortalCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_update_contact_data_without_creating(self):
        from .test_group_portal import _xlsx
        import base64
        headers = ['Grupo', 'Primer Nombre', 'Segundo Nombre', 'Apellido paterno', 'Apellido materno',
                   'Fecha de nacimiento', 'Sexo', 'Nombre completo del padre o tutor', 'Teléfono de emergencia',
                   'Correo electrónico']
        maria, jose = self.maria, self.jose
        rows = [
            # exacto
            [self.g7.name, maria.first_name, maria.second_name or '', maria.last_name_father, maria.last_name_mother,
             maria.birthdate.strftime('%d/%m/%Y'), 'Femenino', 'Laura López', 2221112233, 'laura@example.com'],
            # con error de captura en el apellido y misma fecha
            [self.g7.name, jose.first_name, jose.second_name or '', jose.last_name_father + 'z', jose.last_name_mother,
             jose.birthdate.strftime('%d/%m/%Y'), 'Masculino', 'Pedro Cruz', 2224445566, ''],
            # no existe
            [self.g7.name, 'Nadie', '', 'Inexistente', 'Persona', '01/01/2012', 'Femenino', 'X', 2220000000, ''],
        ]
        before = self.env['rss.insured'].search_count([])
        wiz = self.env['rss.import.wizard'].create({'file': base64.b64encode(_xlsx(rows, headers)),
                                                    'filename': 'tutores.xlsx'})
        wiz.action_load()
        batch = self.env['rss.import.batch'].search([('filename', '=', 'tutores.xlsx')])
        self.assertEqual(len(batch), 1)
        batch.action_update_existing()
        self.assertEqual(batch.state, 'updated')
        self.assertEqual(batch.updated_count, 2)
        self.assertEqual((maria.tutor_name, maria.tutor_phone, maria.tutor_email),
                         ('Laura López', '2221112233', 'laura@example.com'))
        self.assertEqual((jose.tutor_name, jose.tutor_phone), ('Pedro Cruz', '2224445566'))
        self.assertEqual(self.env['rss.insured'].search_count([]), before, 'No crea a nadie')
        missing = batch.line_ids.filtered(lambda l: l.first_name == 'Nadie')
        self.assertIn('No está en la plataforma', missing.message)


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestInsuredTracking(_RssPortalCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_loaded_by_and_payment(self):
        rec = self.maria
        self.assertEqual(rec.loaded_by_id, rec.captured_by_id or rec.create_uid)
        self.assertTrue(rec.load_date)
        self.assertEqual(rec.pay_status, 'unpaid')
        pay = self.env['rss.payment'].create({'group_id': self.g7.id, 'amount': 100, 'year': 2026,
                                              'member_ids': [(6, 0, rec.ids)]})
        self.assertEqual(rec.pay_status, 'unpaid', 'Un borrador no cuenta')
        pay.action_confirm()
        self.assertEqual(rec.pay_status, 'paid')
        self.assertEqual(rec.pay_reference, pay.name)
        self.assertTrue(rec.paid_date)
        action = self.env.ref('red_seguro_scout.action_rss_insured_new')
        self.assertIn('search_default_to_insure', action.context)
        domain = [('has_certificate', '=', False), ('state', 'in', ('draft', 'active')), ('pay_status', '=', 'paid')]
        self.assertIn(rec, self.env['rss.insured'].search(domain))


@tagged('post_install', '-at_install', 'red_seguro_scout')
class TestImportBajas(_RssPortalCommon, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_data()

    def test_bajas_from_list(self):
        from .test_group_portal import _xlsx
        import base64
        from datetime import date
        headers = ['Grupo', 'Primer Nombre', 'Segundo Nombre', 'Apellido paterno', 'Apellido materno',
                   'Fecha de nacimiento', 'Sexo']
        maria, jose = self.maria, self.jose
        maria.action_activate()
        jose.action_activate()

        def row(rec, father=None):
            return [self.g7.name, rec.first_name, rec.second_name or '', father or rec.last_name_father,
                    rec.last_name_mother, rec.birthdate.strftime('%d/%m/%Y'), 'Femenino']
        rows = [row(maria), row(maria),                         # repetida en la lista
                row(jose, jose.last_name_father + 'z'),         # error de captura, misma fecha
                [self.g7.name, 'Nadie', '', 'Inexistente', 'Persona', '01/01/2012', 'Femenino']]
        before = self.env['rss.insured'].search_count([])
        wiz = self.env['rss.import.wizard'].create({'file': base64.b64encode(_xlsx(rows, headers)),
                                                    'filename': 'bajas.xlsx'})
        wiz.action_load()
        batch = self.env['rss.import.batch'].search([('filename', '=', 'bajas.xlsx')])
        action = batch.action_open_baja_wizard()
        baja = self.env['rss.import.baja.wizard'].with_context(action['context']).create(
            {'date_end': date(2026, 12, 2), 'reason': 'Ya no pertenece al grupo'})
        baja.action_apply()
        self.assertEqual(batch.state, 'baja')
        self.assertEqual(batch.baja_count, 2)
        self.assertEqual((maria.state, maria.date_end, maria.baja_reason),
                         ('inactive', date(2026, 12, 2), 'Ya no pertenece al grupo'))
        self.assertEqual(jose.state, 'inactive')
        self.assertEqual(self.env['rss.insured'].search_count([]), before, 'No crea a nadie')
        msgs = batch.line_ids.sorted('sequence').mapped('message')
        self.assertIn('Repetido en la lista', msgs[1])
        self.assertIn('no está en la plataforma', msgs[3])
        # Volver a cargarla en altas: no se duplica y avisa que está de baja
        wiz2 = self.env['rss.import.wizard'].create({'file': base64.b64encode(_xlsx(rows[:1], headers)),
                                                     'filename': 'altas.xlsx'})
        wiz2.action_load()
        line = self.env['rss.import.batch'].search([('filename', '=', 'altas.xlsx')]).line_ids
        self.assertEqual(line.status, 'duplicate')
        self.assertIn('DE BAJA', line.message)

    def test_bajas_one_step_menu(self):
        from .test_group_portal import _xlsx
        import base64
        from datetime import date
        headers = ['Grupo', 'Primer Nombre', 'Segundo Nombre', 'Apellido paterno', 'Apellido materno',
                   'Fecha de nacimiento', 'Sexo']
        maria = self.maria
        maria.action_activate()
        r = [self.g7.name, maria.first_name, maria.second_name or '', maria.last_name_father,
             maria.last_name_mother, maria.birthdate.strftime('%d/%m/%Y'), 'Femenino']
        wiz = self.env['rss.baja.upload.wizard'].create({
            'file': base64.b64encode(_xlsx([r, r], headers)), 'filename': 'bajas_menu.xlsx',
            'date_end': date(2026, 12, 2)})
        action = wiz.action_apply()
        self.assertEqual(action['res_model'], 'rss.import.line')
        self.assertEqual(maria.state, 'inactive')
        batch = self.env['rss.import.batch'].search([('filename', '=', 'bajas_menu.xlsx')])
        self.assertEqual((batch.state, batch.baja_count), ('baja', 1))
        self.assertIn('Repetido en la lista', batch.line_ids.sorted('sequence')[1].message)
        self.env.ref('red_seguro_scout.menu_rss_baja_upload')
