from . import models
from . import controllers


def _post_init_hook(env):
    """En la base del seguro, el encabezado del portal (/mi-grupo, /seguro) muestra la marca del seguro."""
    import base64
    from odoo.tools.misc import file_open
    if not env['ir.module.module'].search_count([('name', '=', 'red_seguro_scout'), ('state', '=', 'installed')]):
        return
    website = env.ref('website.default_website', raise_if_not_found=False)
    if not website:
        return
    try:
        with file_open('red_seguro_scout/static/src/img/emblema_red_seguro_scout.png', 'rb') as f:
            logo = base64.b64encode(f.read())
    except OSError:
        logo = False
    vals = {'name': 'Red Seguro Scout'}
    if logo:
        vals['logo'] = logo
    website.write(vals)
