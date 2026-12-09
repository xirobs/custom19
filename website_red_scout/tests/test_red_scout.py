# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestRedScoutWebsite(HttpCase):

    def test_directory_counts(self):
        data = self.env['red.scout.directory']._public_directory()
        self.assertEqual(data['group_count'], 34)
        self.assertEqual(data['state_count'], 11)
        self.assertEqual(data['country_count'], 2)
        self.assertEqual(len(data['organizations']), 3)
        puebla = dict(data['regions'])['Puebla']
        self.assertEqual([g.number for g in puebla][:3], ['2', '3', '7'])

    def test_page_renders_and_is_homepage(self):
        res = self.url_open('/red')
        self.assertEqual(res.status_code, 200)
        for text in ('Una misma hermandad', 'Capacitación Insignia de Madera', 'Directorio público',
                     'Tenochtitlán ASMI', 'Quiero conocer la Red', 'Bitácora Scout', 'https://kodira.solutions/',
                     'https://seguro.redscouts.services/seguro/entrar'):
            self.assertIn(text, res.text)
        home = self.url_open('/')
        self.assertIn('Una misma hermandad', home.text)
        self.assertEqual(self.url_open('/red/privacidad').status_code, 200)

    def test_platform_links_configurable(self):
        self.env['ir.config_parameter'].sudo().set_param('website_red_scout.bitacora_url', 'https://g7.example.com/web/login')
        text = self.url_open('/red').text
        self.assertEqual(text.count('https://g7.example.com/web/login'), 3)
        self.assertNotIn('href="/seguro/entrar"', text)

    def test_unpublished_hidden(self):
        self.env.ref('website_red_scout.dir_g02').published = False
        self.assertNotIn('Lan-Nakún', self.url_open('/red').text)
        data = self.env['red.scout.directory']._public_directory()
        self.assertEqual(data['group_count'], 33)

    def test_contact_form(self):
        self.authenticate(None, None)
        page = self.url_open('/red')
        token = page.text.split('name="csrf_token" value="')[1].split('"')[0]
        res = self.url_open('/red/contacto', data={
            'csrf_token': token, 'name': 'Ana Pérez', 'email': 'ana@example.com',
            'organization': 'Grupo 99', 'participation': 'independent', 'privacy': '1',
            'message': 'Queremos conocer UKUQALA'})
        self.assertEqual(res.status_code, 200)
        contact = self.env['red.scout.contact'].search([('email', '=', 'ana@example.com')])
        self.assertEqual(len(contact), 1)
        self.assertTrue(contact.privacy_accepted)
        self.assertIn('Ana Pérez', contact.message_ids[:1].body)
        # sin aviso de privacidad no se guarda; con campo trampa tampoco
        self.url_open('/red/contacto', data={'csrf_token': token, 'name': 'B', 'email': 'b@example.com'})
        self.url_open('/red/contacto', data={'csrf_token': token, 'name': 'Bot', 'email': 'bot@example.com',
                                             'privacy': '1', 'website_url': 'http://spam'})
        self.assertFalse(self.env['red.scout.contact'].search([('email', 'in', ['b@example.com', 'bot@example.com'])]))
