# -*- coding: utf-8 -*-
{
    'name': 'Sitio web · Red de Grupos Scouts Independientes',
    'version': '19.0.2.0.0',
    'summary': 'Página institucional de la Red: proyectos, directorio público y formulario de contacto',
    'description': """
Página de presentación de la Red de Grupos Scouts Independientes (Fraternidad · Colaboración · Servicio).

* Portada del sitio con la Red, misión y visión, valores, los ocho proyectos y cómo se participa.
* Directorio público de grupos y organizaciones, administrado desde Odoo y sin datos personales.
* Formulario «Quiero conocer la Red»: las solicitudes llegan a Odoo con aviso a los responsables.
* Enlaces a Red Seguro Scout y Bitácora Scout (configurables en Ajustes).

Se instala en la base propia de la Red (redscouts.services), no en la del seguro ni en la de un grupo.
""",
    'author': 'Kodira Solutions',
    'website': 'https://redscouts.services',
    'category': 'Website',
    'license': 'LGPL-3',
    'depends': ['website', 'mail'],
    'data': [
        'security/red_scout_security.xml',
        'security/ir.model.access.csv',
        'data/red_scout_directory_data.xml',
        'views/red_scout_backend_views.xml',
        'views/red_scout_settings_views.xml',
        'views/red_scout_templates.xml',
        'data/website_data.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'website_red_scout/static/src/scss/red_scout.scss',
            'website_red_scout/static/src/js/red_scout.js',
        ],
    },
    'post_init_hook': '_post_init_hook',
    'installable': True,
    'application': True,
}
