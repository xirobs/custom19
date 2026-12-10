# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install')
class TestRssLanding(HttpCase):

    def test_public_landing(self):
        res = self.url_open('/seguro/conoce')
        self.assertEqual(res.status_code, 200)
        for text in ('Tus scouts protegidos', 'Asegura a tu grupo en cuatro pasos', 'Credencial digital',
                     '/seguro/entrar', 'icon_512.png', 'Preguntas frecuentes'):
            self.assertIn(text, res.text)

    def test_root_redirects_visitors(self):
        res = self.url_open('/', allow_redirects=False)
        self.assertIn('/seguro/conoce', res.headers.get('Location', ''))
        self.env['ir.config_parameter'].sudo().set_param('red_seguro_scout.public_home', '0')
        res = self.url_open('/', allow_redirects=False)
        self.assertNotIn('/seguro/conoce', res.headers.get('Location', ''))

    def test_contact_buttons_from_settings(self):
        self.env['ir.config_parameter'].sudo().set_param('red_seguro_scout.landing_whatsapp', '+52 222 000 0000')
        self.env['ir.config_parameter'].sudo().set_param('red_seguro_scout.landing_email', 'seguro@example.com')
        text = self.url_open('/seguro/conoce').text
        self.assertIn('https://wa.me/522220000000', text)
        self.assertIn('mailto:seguro@example.com', text)

    def test_login_brand(self):
        text = self.url_open('/web/login?redirect=/seguro-app').text
        self.assertIn('o_rss_login_brand', text)
        self.assertIn('Conoce la plataforma', text)


class TestRssPdfCompat(HttpCase):

    def test_page_text_old_and_new_api(self):
        from odoo.addons.red_seguro_scout.models import rss_pdf

        class OldPage:  # PyPDF2 1.x
            def extractText(self):
                return 'POLIZA AP30101716'

        class NewPage:
            def extract_text(self, **kw):
                return 'CERTIFICADO 392'

        class OldWriter:
            def __init__(self):
                self.pages = []

            def addPage(self, page):
                self.pages.append(page)

        self.assertEqual(rss_pdf.page_text(OldPage()), 'POLIZA AP30101716')
        self.assertEqual(rss_pdf.page_text(NewPage()), 'CERTIFICADO 392')
        writer = OldWriter()
        rss_pdf.add_page(writer, 'p1')
        self.assertEqual(writer.pages, ['p1'])

    def test_weak_engine_blocks_reading(self):
        from unittest.mock import patch
        from odoo.exceptions import UserError
        batch = self.env['rss.certificate.batch'].create({'name': 'Prueba'})
        with patch('odoo.addons.red_seguro_scout.models.rss_certificate.weak_text_engine', return_value=True):
            with self.assertRaisesRegex(UserError, 'pip install pypdf'):
                batch.action_read()
