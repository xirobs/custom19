from . import models
from . import controllers


def _post_init_hook(env):
    """El sitio de esta base es el de la Red: nombre y flor de lis en pestañas, favicon y portal."""
    import base64
    from odoo.tools.misc import file_open
    website = env.ref('website.default_website', raise_if_not_found=False)
    if not website:
        return
    with file_open('website_red_scout/static/src/img/flor_de_lis.png', 'rb') as f:
        logo = base64.b64encode(f.read())
    website.write({'name': 'Red de Grupos Scouts Independientes', 'logo': logo, 'favicon': logo})
