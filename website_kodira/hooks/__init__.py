# -*- coding: utf-8 -*-
import base64
import logging

from odoo.tools.misc import file_open

_logger = logging.getLogger(__name__)

PARAM_PREFIX = 'website_kodira.backup'
EMPTY = '__empty__'

# Menús de la plantilla que se redirigen a las páginas de Kodira
MENU_REDIRECTS = {
    '/our-services': '/servicios',
    '/about-us': '/nosotros',
    '/customers': '/historias-de-exito',
    '/success-stories': '/historias-de-exito',
}
# Menús que se reconocen por nombre (la plantilla puede usar otra URL)
MENU_NAME_REDIRECTS = {
    'historias': '/historias-de-exito',
    'success': '/historias-de-exito',
    'casos de éxito': '/historias-de-exito',
}

# Teléfono de ejemplo de las plantillas de Odoo -> teléfono de Kodira
PHONE_REPLACEMENTS = [
    ('tel:+1 555-555-5556', 'tel:+522216209805'),
    ('+1 555-555-5556', '+52 221-620-9805'),
]
KODIRA_PHONE = '+52 221-620-9805'

# Paleta de colores de la marca (o-color-1 = principal, botones)
PALETTE_URL = '/website/static/src/scss/options/colors/user_color_palette.scss'
PALETTE_BUNDLE = 'web.assets_frontend'
KODIRA_PALETTE = {
    'o-color-1': '#029CB2',  # turquesa: botones y acentos
    'o-color-2': '#032A55',  # azul marino: secundario
    'o-color-3': '#F3F7FA',  # fondo claro
    'o-color-4': '#FFFFFF',  # blanco
    'o-color-5': '#12263F',  # texto oscuro
}


def _icp(env):
    return env['ir.config_parameter'].sudo()


def _backup(icp, key, value):
    """Guarda un respaldo solo la primera vez (no pisa el valor original)."""
    if icp.get_param(key) is None:
        icp.set_param(key, value if value else EMPTY)


def _restore_value(icp, key):
    value = icp.get_param(key)
    if value is None:
        return None
    return '' if value == EMPTY else value


# ---------------------------------------------------------------------------
# Pasos de configuración (idempotentes: se pueden correr más de una vez)
# ---------------------------------------------------------------------------

def _setup_pages_logo_menus(env, website, icp):
    key = f'{PARAM_PREFIX}.{website.id}'
    _backup(icp, f'{key}.homepage_url', website.homepage_url or '')
    website.homepage_url = '/inicio'

    if icp.get_param(f'{key}.logo_attachment') is None:
        if website.logo:
            attachment = env['ir.attachment'].sudo().create({
                'name': f'website_kodira_logo_backup_{website.id}',
                'datas': website.logo,
                'res_model': 'website',
                'res_id': website.id,
            })
            icp.set_param(f'{key}.logo_attachment', str(attachment.id))
        else:
            icp.set_param(f'{key}.logo_attachment', EMPTY)
    with file_open('website_kodira/static/src/img/kodira_logo_web.png', 'rb') as f:
        website.logo = base64.b64encode(f.read())

    menus = env['website.menu'].sudo().search([
        ('website_id', '=', website.id),
        ('url', 'in', list(MENU_REDIRECTS)),
    ])
    for menu in menus:
        _backup(icp, f'{key}.menu.{menu.id}', menu.url)
        menu.url = MENU_REDIRECTS[menu.url]
    for menu in env['website.menu'].sudo().search([('website_id', '=', website.id)]):
        name = (menu.name or '').lower()
        for word, url in MENU_NAME_REDIRECTS.items():
            if word in name and menu.url != url:
                _backup(icp, f'{key}.menu.{menu.id}', menu.url)
                menu.url = url
                break

    top_menu = website.menu_id
    if top_menu:
        existing = set(env['website.menu'].sudo().search([('website_id', '=', website.id)]).mapped('url'))
        for url, name, seq in (('/servicios', 'Servicios', 20),
                               ('/historias-de-exito', 'Historias de éxito', 30),
                               ('/nosotros', 'Nosotros', 40)):
            if url not in existing:
                new_menu = env['website.menu'].sudo().create({
                    'name': name,
                    'url': url,
                    'parent_id': top_menu.id,
                    'website_id': website.id,
                    'sequence': seq,
                })
                icp.set_param(f'{key}.created_menu.{new_menu.id}', '1')


def _setup_phone(env, website, icp):
    """Cambia el teléfono de ejemplo (+1 555-555-5556) en el encabezado y demás
    bloques del sitio. En vistas genéricas crea la copia propia del sitio web
    (como hace el editor), así no se toca el código de Odoo."""
    key = f'{PARAM_PREFIX}.{website.id}'
    View = env['ir.ui.view'].sudo().with_context(active_test=False)
    views = View.search([('arch_db', 'like', '555-555-5556')])
    specific_keys = set(views.filtered(lambda v: v.website_id == website).mapped('key'))
    for view in views:
        if view.website_id and view.website_id != website:
            continue
        if (view.key or '').startswith(('website.s_', 'website.configurator_')):
            continue  # plantillas de bloques del editor: no se tocan
        if not view.website_id and view.key in specific_keys:
            continue  # el sitio ya tiene su propia copia de esta vista
        arch = view.arch_db
        new_arch = arch
        for old, new in PHONE_REPLACEMENTS:
            new_arch = new_arch.replace(old, new)
        if new_arch == arch:
            continue
        if view.website_id:
            view.arch_db = new_arch
            icp.set_param(f'{key}.phone_view.{view.id}', 'modified')
        else:
            before = set(View.search([('key', '=', view.key), ('website_id', '=', website.id)]).ids)
            view.with_context(website_id=website.id).write({'arch_db': new_arch})
            created = View.search([('key', '=', view.key), ('website_id', '=', website.id)]).filtered(
                lambda v: v.id not in before)
            for cow in created:
                icp.set_param(f'{key}.phone_view.{cow.id}', 'created')

    company = website.company_id.sudo()
    _backup(icp, f'{key}.company_phone', company.phone or '')
    company.phone = KODIRA_PHONE


def _setup_palette(env, icp):
    Attachment = env['ir.attachment'].sudo()
    custom_url = env['website.assets']._make_custom_asset_url(PALETTE_URL, PALETTE_BUNDLE)
    if icp.get_param(f'{PARAM_PREFIX}.palette') is None:
        current = Attachment.search([('url', '=', custom_url)], limit=1)
        if current:
            backup = Attachment.create({
                'name': 'website_kodira_palette_backup',
                'datas': current.datas,
                'mimetype': 'text/scss',
            })
            icp.set_param(f'{PARAM_PREFIX}.palette', str(backup.id))
        else:
            icp.set_param(f'{PARAM_PREFIX}.palette', EMPTY)
    env['website.assets'].make_scss_customization(PALETTE_URL, KODIRA_PALETTE)


def setup_kodira(env):
    icp = _icp(env)
    for website in env['website'].sudo().search([]):
        _setup_pages_logo_menus(env, website, icp)
        _setup_phone(env, website, icp)
        _logger.info('website_kodira: sitio %s configurado', website.name)
    _setup_palette(env, icp)


def post_init_hook(env):
    """Al instalar: portada, logo, menús, teléfono y colores de Kodira.
    Todo lo anterior se respalda para restaurarlo al desinstalar."""
    setup_kodira(env)


# ---------------------------------------------------------------------------
# Desinstalación
# ---------------------------------------------------------------------------

def uninstall_hook(env):
    icp = _icp(env)
    View = env['ir.ui.view'].sudo().with_context(active_test=False)
    for website in env['website'].sudo().search([]):
        key = f'{PARAM_PREFIX}.{website.id}'
        prev_home = _restore_value(icp, f'{key}.homepage_url')
        if prev_home is not None:
            website.homepage_url = prev_home or False
        att_id = _restore_value(icp, f'{key}.logo_attachment')
        if att_id:
            att = env['ir.attachment'].sudo().browse(int(att_id)).exists()
            if att:
                website.logo = att.datas
                att.unlink()
        prev_phone = _restore_value(icp, f'{key}.company_phone')
        if prev_phone is not None:
            website.company_id.sudo().phone = prev_phone or False

    params = icp.search([('key', '=like', f'{PARAM_PREFIX}.%')])
    for param in params:
        if '.menu.' in param.key:
            menu = env['website.menu'].sudo().browse(int(param.key.rsplit('.', 1)[1])).exists()
            if menu:
                menu.url = param.value
        elif '.created_menu.' in param.key:
            env['website.menu'].sudo().browse(int(param.key.rsplit('.', 1)[1])).exists().unlink()
        elif '.phone_view.' in param.key:
            view = View.browse(int(param.key.rsplit('.', 1)[1])).exists()
            if not view:
                continue
            if param.value == 'created':
                view.unlink()
            else:
                arch = view.arch_db
                for old, new in PHONE_REPLACEMENTS:
                    arch = arch.replace(new, old)
                view.arch_db = arch

    palette = _restore_value(icp, f'{PARAM_PREFIX}.palette')
    if palette is not None:
        Attachment = env['ir.attachment'].sudo()
        custom_url = env['website.assets']._make_custom_asset_url(PALETTE_URL, PALETTE_BUNDLE)
        if palette:
            backup = Attachment.browse(int(palette)).exists()
            if backup:
                content = base64.b64decode(backup.datas).decode()
                env['website.assets'].save_asset(PALETTE_URL, PALETTE_BUNDLE, content, 'scss')
                backup.unlink()
        else:
            env['website.assets'].reset_asset(PALETTE_URL, PALETTE_BUNDLE)
    params.unlink()
