# -*- coding: utf-8 -*-
"""Página pública de BitaScout (beneficios, funciones, contacto y aviso de privacidad)."""
import re
import time

from odoo import _, http
from odoo.http import request
from odoo.addons.web.controllers.home import Home

from ..models.scout_promo import MEMBER_RANGES, PROMO_INTERESTS

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class ScoutPromo(http.Controller):

    def _promo_values(self, **extra):
        company = request.env.company.sudo()
        values = {
            'company': company,
            'interests': PROMO_INTERESTS,
            'member_ranges': MEMBER_RANGES,
            'whatsapp_url': company._scout_promo_whatsapp_url(
                'Hola, me interesa BitaScout para mi grupo.'),
            'promo_brand': company.scout_promo_brand or '',
            'form_ts': int(time.time()),
            'post': {},
        }
        values.update(extra)
        return values

    @http.route(['/bitascout', '/plataforma-scout'], type='http', auth='public', website=True, sitemap=True)
    def scout_promo_page(self, enviado=None, **kw):
        return request.render('scout_management.scout_promo_page', self._promo_values(sent=bool(enviado)))

    @http.route(['/bitascout/aviso-de-privacidad'], type='http', auth='public', website=True, sitemap=True)
    def bitascout_privacy(self, **kw):
        return request.render('scout_management.bitascout_privacy_page', {'company': request.env.company.sudo()})

    @http.route(['/bitascout/contacto', '/plataforma-scout/contacto'], type='http', auth='public', website=True,
                methods=['POST'])
    def scout_promo_contact(self, **post):
        # Trampa para robots: el campo "website" está oculto y un formulario enviado en menos de 3 s no es humano.
        try:
            too_fast = time.time() - int(post.get('form_ts') or 0) < 3
        except ValueError:
            too_fast = True
        if post.get('website') or too_fast:
            return request.redirect('/bitascout?enviado=1#contacto')
        errors = []
        if len((post.get('name') or '').strip()) < 3:
            errors.append(_('Escribe tu nombre.'))
        email = (post.get('email') or '').strip()
        phone = re.sub(r'\D', '', post.get('phone') or '')
        if not email and len(phone) < 10:
            errors.append(_('Déjanos un correo o un teléfono para contactarte.'))
        if email and not EMAIL_RE.match(email):
            errors.append(_('Revisa el correo.'))
        if errors:
            return request.render('scout_management.scout_promo_page',
                                  self._promo_values(errors=errors, post=post))
        request.env['scout.promo.lead'].sudo()._scout_create_from_web(post)
        return request.redirect('/bitascout?enviado=1#contacto')


class BitaScoutHome(Home):
    """Quien llega a la raíz del sitio sin sesión ve la página de BitaScout (si está activado)."""

    @http.route()
    def index(self, s_action=None, db=None, **kw):
        if request.db and not request.session.uid and not kw:
            company = request.env['res.company'].sudo().search([], order='sequence, id', limit=1)
            if company.scout_promo_home:
                return request.redirect('/bitascout')
        return super().index(s_action=s_action, db=db, **kw)
