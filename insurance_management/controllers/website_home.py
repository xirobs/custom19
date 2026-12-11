# -*- coding: utf-8 -*-
"""Página pública de Respaldo Patrimonial (Vive Seguro), acceso con la marca y página de inicio del usuario.

* «/» muestra la página del seguro a los visitantes (sin sesión). Con sesión se comporta como siempre.
  Se apaga con el parámetro de sistema ``insurance_management.public_home`` = False
  (por ejemplo si en la misma base se instala el módulo Sitio web con su propia portada).
* «/vive-seguro»: la página; su formulario crea un prospecto en el CRM de seguros.
* Al iniciar sesión, el equipo de portal entra directo a «/equipo».
"""

import logging
import re

from urllib.parse import quote

from odoo import _, fields, http
from odoo.http import request
from odoo.addons.web.controllers.home import Home
from odoo.addons.web.controllers.webmanifest import WebManifest

_logger = logging.getLogger(__name__)

ICP_PUBLIC_HOME = "insurance_management.public_home"
INTERESTS = [
    ("gmm", "Gastos Médicos Mayores", ("médic", "medic", "gastos")),
    ("vida", "Seguro de Vida", ("vida",)),
    ("ahorro", "Ahorro, inversión y retiro", ("vida",)),
    ("educacion", "Educación de mis hijos", ("vida",)),
    ("accidentes", "Accidentes personales", ("accident",)),
    ("autos", "Autos", ("auto",)),
    ("danos", "Hogar o empresa (daños)", ("dano", "daño", "hogar")),
    ("otro", "Otro / no estoy seguro", ()),
    ("plataforma", "Vive Seguro para mi agencia (soy asesor)", ()),
]


def _public_home_enabled():
    if not request.db:
        return False
    try:
        value = request.env["ir.config_parameter"].sudo().get_param(ICP_PUBLIC_HOME, "True")
    except Exception:  # noqa: BLE001 - sin base todavía
        return False
    return str(value).lower() not in ("false", "0", "no")


class ViveSeguroHome(Home):

    # mismo tipo de ruta que la portada de «Sitio web» (auth="public"): con auth="none" el usuario quedaba
    # vacío y la portada del sitio fallaba con «Expected singleton: res.users()» al tener sesión iniciada
    @http.route("/", type="http", auth="public", website=True, sitemap=True)
    def index(self, s_action=None, db=None, **kw):
        if not request.session.uid and _public_home_enabled():
            return request.redirect("/seguros")
        return super().index(s_action=s_action, db=db, **kw)

    def _login_redirect(self, uid, redirect=None):
        if not redirect and request.db:
            user = request.env["res.users"].sudo().browse(uid)
            if user.exists() and not user._is_internal() and getattr(user, "ins_portal_access", False):
                return "/equipo"
        return super()._login_redirect(uid, redirect=redirect)


class ViveSeguroSite(http.Controller):

    def _site_values(self, **extra):
        company = request.env["res.company"].sudo().search([], limit=1)
        phone = company.phone or ""
        digits = re.sub(r"\D", "", phone)
        if len(digits) == 10:
            digits = "52" + digits
        values = {
            "company": company,
            "phone": phone,
            "wa_url": ("https://wa.me/%s?text=%s" % (digits, "Hola,%20me%20interesa%20información%20sobre%20un%20seguro"))
            if digits else False,
            "interests": INTERESTS,
            "x_icon": "/insurance_management/static/img/favicon_64.png",
            "sent": False,
            "error": False,
        }
        values.update(extra)
        return values

    NEWS_SECTIONS = [
        ("seguros", "Seguros", "Aseguradoras, reformas y tus pólizas"),
        ("salud", "Salud", "Prevención, bienestar y salud pública"),
        ("finanzas", "Finanzas", "Tu dinero, ahorro y economía"),
    ]
    NEWS_ICONS = {"seguros": "fa-shield", "salud": "fa-heartbeat", "finanzas": "fa-line-chart", "guia": "fa-book"}
    MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
              "noviembre", "diciembre"]
    DAYS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

    def _news_values(self, **extra):
        months = self.MONTHS
        fdate = lambda d: "%s de %s de %s" % (d.day, months[d.month - 1], d.year) if d else ""
        today = fields.Date.context_today(request.env["res.users"].sudo())
        values = self._site_values(
            sections=self.NEWS_SECTIONS, icons=self.NEWS_ICONS, fdate=fdate, mode="front", section=False,
            page_title=False, url_quote=quote,
            today_label="%s %s" % (self.DAYS[today.weekday()].capitalize(), fdate(today)),
        )
        values.update(extra)
        return values

    @http.route(["/seguros"], type="http", auth="public", website=True, sitemap=True)
    def portal(self, seccion=None, **kw):
        """Portada informativa: noticias de salud, seguros y finanzas, y el anuncio del programa Vive Seguro."""
        News = request.env["insurance.news"].sudo()
        labels = {k: l for k, l, _d in self.NEWS_SECTIONS}
        if seccion in labels:
            return request.render("insurance_management.vs_portal", self._news_values(
                mode="section", section=seccion, section_label=labels[seccion], page_title=labels[seccion],
                news=News.portal_news(seccion)))
        return request.render("insurance_management.vs_portal", self._news_values(news=News.portal_news(limit=60)))

    @http.route(["/seguros/noticia/<string:slug>"], type="http", auth="public", website=True, sitemap=False)
    def news_article(self, slug, **kw):
        match = re.search(r"(\d+)$", slug or "")
        article = request.env["insurance.news"].sudo().browse(int(match.group(1))).exists() if match else None
        if not article or not article.published:
            return request.redirect("/seguros")
        related = request.env["insurance.news"].portal_news(limit=8) - article
        share_url = request.httprequest.url_root.rstrip("/") + "/seguros/noticia/" + article.slug
        return request.render("insurance_management.vs_portal", self._news_values(
            mode="article", article=article, related=related[:6], page_title=article.name, news=related,
            share_url=share_url))

    @http.route(["/vive-seguro"], type="http", auth="public", website=True, sitemap=True)
    def landing(self, enviado=None, interes=None, **kw):
        extra = {"sent": bool(enviado)}
        if interes and any(k == interes for k, _l, _n in INTERESTS):
            extra["form"] = {"interes": interes}
        return request.render("insurance_management.vs_landing", self._site_values(**extra))

    @http.route(["/vive-seguro/contacto"], type="http", auth="public", website=True, methods=["POST"], csrf=True)
    def contact(self, **post):
        # campo trampa: los robots lo llenan, las personas no lo ven
        if post.get("sitio_web"):
            return request.redirect("/vive-seguro?enviado=1#contacto")
        name = " ".join((post.get("nombre") or "").split())[:120]
        phone = re.sub(r"[^\d+ ]", "", post.get("telefono") or "")[:30].strip()
        email = (post.get("correo") or "").strip()[:120]
        if not name or not (phone or email):
            values = self._site_values(error=_("Escribe tu nombre y un teléfono o correo para poder contactarte."),
                                       form=post)
            return request.render("insurance_management.vs_landing", values)
        key = post.get("interes") or "otro"
        label, needles = next(((lbl, nd) for k, lbl, nd in INTERESTS if k == key), (INTERESTS[-1][1], ()))
        env = request.env(su=True)
        ramo = env["insurance.policy.type"]
        for needle in needles:
            ramo = env["insurance.policy.type"].search([("name", "ilike", needle)], limit=1)
            if ramo:
                break
        tag = env.ref("insurance_management.crm_tag_web", raise_if_not_found=False)
        message = (post.get("mensaje") or "").strip()[:2000]
        vals = {
            "name": _("Sitio web: %(name)s · %(interest)s") % {"name": name, "interest": label},
            "contact_name": name,
            "phone": phone or False,
            "email_from": email or False,
            "type": "opportunity",
            "is_insurance_opportunity": True,
            "description": _("Interés: %(interest)s\nHorario preferido: %(when)s\n\n%(msg)s") % {
                "interest": label, "when": post.get("horario") or "—", "msg": message},
        }
        if ramo:
            vals["insurance_policy_type_id"] = ramo.id
        if tag:
            vals["tag_ids"] = [(4, tag.id)]
        try:
            env["crm.lead"].create(vals)
        except Exception:  # noqa: BLE001 - nunca mostrar un error técnico al visitante
            _logger.exception("Vive Seguro: no se pudo crear el prospecto del sitio web")
            values = self._site_values(error=_("No pudimos registrar tu mensaje. Escríbenos por WhatsApp, por favor."),
                                       form=post)
            return request.render("insurance_management.vs_landing", values)
        return request.redirect("/vive-seguro?enviado=1#contacto")


APP_ICONS = [
    {"src": "/insurance_management/static/img/app_icon_192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/insurance_management/static/img/app_icon_512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
    {"src": "/insurance_management/static/img/app_icon_maskable_512.png", "sizes": "512x512", "type": "image/png",
     "purpose": "maskable"},
]


class ViveSeguroManifest(WebManifest):
    """La app instalable (celular o computadora) usa el ícono y el nombre de Vive Seguro."""

    def _get_webmanifest(self):
        manifest = super()._get_webmanifest()
        manifest.update({
            "icons": APP_ICONS,
            "background_color": "#3b2f96",
            "theme_color": "#3b2f96",
        })
        return manifest

    @http.route("/vive-seguro/manifest.webmanifest", type="http", auth="public", methods=["GET"], readonly=True)
    def vive_seguro_manifest(self):
        """App del equipo (portal): se abre directo en /equipo."""
        name = request.env["ir.config_parameter"].sudo().get_param("web.web_app_name") or "Vive Seguro"
        manifest = {
            "name": name,
            "short_name": "Vive Seguro",
            "id": "/equipo",
            "start_url": "/equipo",
            "scope": "/",
            "display": "standalone",
            "background_color": "#3b2f96",
            "theme_color": "#3b2f96",
            "icons": APP_ICONS,
            "prefer_related_applications": False,
        }
        return request.make_json_response(manifest, {"Content-Type": "application/manifest+json"})
