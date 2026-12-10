# -*- coding: utf-8 -*-
"""App instalable de Red Seguro Scout (solo este módulo).

Es independiente de la app de BitaScout: su propio nombre, ícono, identificador y
punto de entrada (/seguro-app), que lleva a cada quien a su portal.
"""
import json

from odoo import http
from odoo.http import request
from odoo.addons.portal.controllers.web import Home as PortalHome

WINE = '#6E0B14'
CREAM = '#F8F1E7'
ICON_BASE = '/red_seguro_scout/static/src/img/app/'


class RssApp(http.Controller):

    @http.route(['/seguro-app'], type='http', auth='public', website=True, sitemap=False)
    def rss_app_start(self, **kw):
        """Punto de entrada del ícono: representante → /mi-grupo, asesor → /seguro."""
        request.env['rss.group.member']._rss_mark_app()
        user = request.env.user
        if user._is_public():
            return request.redirect('/web/login?redirect=/seguro-app')
        if request.env['rss.group.member']._for_user(user):
            return request.redirect('/mi-grupo')
        if request.env['rss.advisor']._for_user(user):
            return request.redirect('/seguro')
        if user._is_internal() and user.has_group('red_seguro_scout.group_rss_user'):
            return request.redirect('/odoo/action-red_seguro_scout.rss_insured_action')
        return request.redirect('/my')

    @http.route(['/seguro-app/entrar', '/seguro/entrar'], type='http', auth='public', website=True,
                sitemap=False)
    def rss_app_login(self, **kw):
        """Liga para compartir con representantes y asesores: entrada con la imagen del seguro."""
        request.env['rss.group.member']._rss_mark_app()
        if not request.env.user._is_public():
            return request.redirect('/seguro-app')
        return request.redirect('/web/login?redirect=/seguro-app')

    @http.route(['/seguro-app/manifest.webmanifest'], type='http', auth='public', methods=['GET'],
                readonly=True, sitemap=False)
    def rss_app_manifest(self, **kw):
        manifest = {
            'id': '/seguro-app',
            'name': 'Red Seguro Scout',
            'short_name': 'Seguro Scout',
            'description': 'Asegurados, pagos, certificados y siniestros de tu grupo scout',
            'lang': 'es-MX',
            'start_url': '/seguro-app',
            'scope': '/',
            'display': 'standalone',
            'orientation': 'portrait',
            'background_color': CREAM,
            'theme_color': WINE,
            'icons': [
                {'src': ICON_BASE + 'icon_192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
                {'src': ICON_BASE + 'icon_512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
                {'src': ICON_BASE + 'maskable_512.png', 'sizes': '512x512', 'type': 'image/png',
                 'purpose': 'maskable'},
            ],
            'shortcuts': [
                {'name': 'Cargar asegurados', 'url': '/mi-grupo/importar',
                 'icons': [{'src': ICON_BASE + 'icon_192.png', 'sizes': '192x192'}]},
                {'name': 'Certificados', 'url': '/mi-grupo/certificados',
                 'icons': [{'src': ICON_BASE + 'icon_192.png', 'sizes': '192x192'}]},
            ],
        }
        return request.make_response(json.dumps(manifest, ensure_ascii=False), [
            ('Content-Type', 'application/manifest+json; charset=utf-8'),
            ('Cache-Control', 'public, max-age=3600')])


class RssLoginHome(PortalHome):

    @http.route()
    def web_login(self, redirect=None, **kw):
        if request.env['rss.group.member'].sudo()._rss_is_login_redirect(redirect):
            request.env['rss.group.member']._rss_mark_app()
        return super().web_login(redirect=redirect, **kw)

    def _login_redirect(self, uid, redirect=None):
        """Representantes y asesores del seguro llegan a su portal, no a «Mi cuenta» de BitaScout."""
        if not redirect:
            user = request.env['res.users'].sudo().browse(uid)
            if user.share and (request.env['rss.group.member'].sudo()._for_user(user)
                               or request.env['rss.advisor'].sudo()._for_user(user)):
                redirect = '/seguro-app'
                request.env['rss.group.member']._rss_mark_app()
        return super()._login_redirect(uid, redirect=redirect)


class RssLandingHome(RssLoginHome):
    """Quien entra a la dirección del seguro sin sesión ve la página de presentación, no el login."""

    @http.route()
    def index(self, *args, **kw):
        if request.db and not request.session.uid:
            enabled = request.env['ir.config_parameter'].sudo().get_param('red_seguro_scout.public_home', '1')
            if enabled not in ('0', 'False', 'false'):
                return request.redirect('/seguro/conoce')
        return super().index(*args, **kw)


class RssLanding(http.Controller):

    @http.route(['/seguro/conoce'], type='http', auth='public', sitemap=True)
    def rss_landing(self, **kw):
        company = request.env.company.sudo()
        get = request.env['ir.config_parameter'].sudo().get_param
        whatsapp = ''.join(c for c in (get('red_seguro_scout.landing_whatsapp') or '') if c.isdigit())
        return request.render('red_seguro_scout.rss_landing', {
            'contact_email': get('red_seguro_scout.landing_email') or company.email or '',
            'contact_whatsapp': whatsapp,
            'red_url': get('red_seguro_scout.red_url') or 'https://redscouts.services/',
            'logged_in': bool(request.session.uid),
        })
