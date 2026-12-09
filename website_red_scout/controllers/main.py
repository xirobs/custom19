# -*- coding: utf-8 -*-
import re

from odoo import http
from odoo.http import request

from ..models.red_scout_settings import platform_urls

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
PARTICIPATION = ('independent', 'associated', 'organization', 'other')


class RedScoutWebsite(http.Controller):

    @http.route(['/red', '/red-grupos-scouts-independientes'], type='http', auth='public', website=True,
                sitemap=True)
    def red_home(self, enviado=None, error=None, **kw):
        values = request.env['red.scout.directory']._public_directory()
        values.update(sent=bool(enviado), error=error, **platform_urls(request.env))
        return request.render('website_red_scout.page_red', values)

    @http.route(['/red/contacto'], type='http', auth='public', website=True, methods=['POST'], sitemap=False)
    def red_contact(self, **post):
        if post.get('website_url'):  # campo trampa para robots
            return request.redirect('/red?enviado=1#contacto')
        name = (post.get('name') or '').strip()[:120]
        email = (post.get('email') or '').strip()[:160]
        if not name or not EMAIL_RE.match(email):
            return request.redirect('/red?error=datos#contacto')
        if not post.get('privacy'):
            return request.redirect('/red?error=privacidad#contacto')
        participation = post.get('participation')
        contact = request.env['red.scout.contact'].sudo().create({
            'name': name,
            'email': email,
            'organization': (post.get('organization') or '').strip()[:160],
            'city': (post.get('city') or '').strip()[:120],
            'participation': participation if participation in PARTICIPATION else False,
            'message': (post.get('message') or '').strip()[:3000],
            'privacy_accepted': True,
        })
        contact._announce()
        return request.redirect('/red?enviado=1#contacto')

    @http.route(['/red/privacidad'], type='http', auth='public', website=True, sitemap=True)
    def red_privacy(self, **kw):
        return request.render('website_red_scout.page_red_privacy', {})
