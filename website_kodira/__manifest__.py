# -*- coding: utf-8 -*-
{
    'name': 'Kodira Solutions - Sitio web',
    'version': '19.0.1.2.0',
    'summary': 'Sitio web corporativo de Kodira Solutions: inicio, servicios, nosotros y pie de página',
    'description': """
Sitio web de Kodira Solutions
=============================
* Página de inicio (/inicio) que se sirve como portada en /.
* Páginas de servicios (/servicios), nosotros (/nosotros) e historias de éxito (/historias-de-exito).
* Pie de página y copyright con la marca Kodira.
* Logo de Kodira como logo del sitio.
* Todo el contenido queda editable desde el editor del sitio web.

Al desinstalar, se restauran la portada, los menús y el logo anteriores.
""",
    'author': 'Kodira Solutions',
    'website': 'https://kodira.solutions',
    'category': 'Website/Website',
    'license': 'LGPL-3',
    'depends': ['website'],
    'data': [
        'views/layout.xml',
        'views/page_inicio.xml',
        'views/page_servicios.xml',
        'views/page_nosotros.xml',
        'views/page_historias.xml',
        'data/website_pages.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'website_kodira/static/src/scss/kodira.scss',
        ],
    },
    'images': ['static/description/icon.png'],
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': False,
}
