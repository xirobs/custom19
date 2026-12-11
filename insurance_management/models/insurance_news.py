# -*- coding: utf-8 -*-
"""Noticias del portal informativo (salud, seguros y finanzas en México).

Cada nota es un resumen propio con su fuente y enlace a la nota original. Se publican en «/seguros».
"""

import re
import unicodedata

from odoo import api, fields, models

CATEGORIES = [
    ("seguros", "Seguros"),
    ("salud", "Salud"),
    ("finanzas", "Finanzas"),
    ("guia", "Vive protegido"),
]


def slugify(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:80] or "nota"


class InsuranceNews(models.Model):
    _name = "insurance.news"
    _description = "Noticia del portal informativo"
    _order = "featured desc, date desc, id desc"

    name = fields.Char(string="Título", required=True)
    category = fields.Selection(CATEGORIES, string="Sección", required=True, default="seguros", index=True)
    date = fields.Date(string="Fecha", required=True, default=fields.Date.context_today, index=True)
    summary = fields.Text(string="Entrada", required=True, help="Uno o dos renglones que aparecen en la portada.")
    body = fields.Html(string="Nota", sanitize=True)
    source_name = fields.Char(string="Fuente")
    source_url = fields.Char(string="Enlace a la nota original")
    image = fields.Image(string="Imagen", max_width=1600, max_height=1000,
                         help="Opcional. Usa solo fotos propias o con permiso de uso.")
    featured = fields.Boolean(string="Nota principal", help="Aparece grande en la portada.")
    published = fields.Boolean(string="Publicada", default=True, index=True)
    slug = fields.Char(compute="_compute_slug")
    category_label = fields.Char(compute="_compute_slug")

    @api.depends("name", "category")
    def _compute_slug(self):
        labels = dict(CATEGORIES)
        for rec in self:
            rec.slug = "%s-%s" % (slugify(rec.name), rec.id or 0)
            rec.category_label = labels.get(rec.category, "")

    @api.model
    def portal_news(self, category=None, limit=None):
        domain = [("published", "=", True)]
        if category in dict(CATEGORIES):
            domain.append(("category", "=", category))
        return self.sudo().search(domain, limit=limit)
