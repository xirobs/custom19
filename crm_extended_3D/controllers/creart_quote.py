"""Cotización para clientes: enlace público de la cotización y solicitud web con estimado."""

from datetime import timedelta
from urllib.parse import quote as url_quote

from werkzeug.exceptions import NotFound

from odoo import _, fields, http
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools import plaintext2html

from odoo.addons.crm_extended_3D.models.crm_lead_quote import QUOTE_VALID_DAYS


def money(value):
    return "$ {:,.2f}".format(value or 0)


def money0(value):
    return "$ {:,.2f}".format(value or 0)


class CreartQuote(http.Controller):

    # ------------------------------------------------------------------
    # Cotización que recibe el cliente (enlace con código)
    # ------------------------------------------------------------------
    def _lead_by_token(self, token):
        if not token or len(token) < 16:
            raise NotFound()
        lead = request.env["crm.lead"].sudo().with_context(active_test=False).search(
            [("quote_token", "=", token)], limit=1)
        if not lead:
            raise NotFound()
        return lead

    @http.route("/cotizacion/<string:token>", type="http", auth="public", sitemap=False)
    def quote_view(self, token, ok=None, **kw):
        lead = self._lead_by_token(token)
        company = lead.company_id or request.env["res.company"].sudo().search([], limit=1)
        no_charge = bool(lead.creart_no_charge)
        amounts = lead._creart_quote_amounts()
        qty, subtotal, total = amounts["qty"], amounts["subtotal"], amounts["total"]
        quote_date = lead.quote_date or fields.Date.context_today(lead)
        valid_until = quote_date + timedelta(days=QUOTE_VALID_DAYS)
        today = fields.Date.context_today(lead)
        advance = lead._creart_advance_amount(total)
        return request.render("crm_extended_3D.quote_doc", {
            "lead": lead, "company": company, "qty": qty, "no_charge": no_charge,
            "unit": amounts["unit"], "subtotal": subtotal,
            "iva": max(total - subtotal, 0.0), "iva_pct": amounts["tax_pct"],
            "payment_terms": lead._creart_payment_term_text(),
            "logo": "/logo.png?company=%s" % company.id,
            "total": total, "advance": advance, "quote_date": quote_date.strftime("%d/%m/%Y"),
            "valid_until": valid_until.strftime("%d/%m/%Y"), "expired": today > valid_until,
            "delivery": lead.delivery_date.strftime("%d/%m/%Y") if lead.delivery_date else None,
            "money": money, "token": token, "ok": ok, "csrf": request.csrf_token(),
            "available": bool(subtotal) or no_charge,
        })

    @http.route("/cotizacion/<string:token>/aceptar", type="http", auth="public",
                methods=["POST"], sitemap=False)
    def quote_accept(self, token, **post):
        lead = self._lead_by_token(token)
        lead.message_post(
            body=_("El cliente aceptó la cotización desde el enlace. Confirma anticipo y fecha de entrega."),
            message_type="comment", subtype_xmlid="mail.mt_note",
            author_id=request.env.ref("base.partner_root").id,
        )
        return request.redirect(f"/cotizacion/{token}?ok=aceptada")

    # ------------------------------------------------------------------
    # Solicitud web con estimado
    # ------------------------------------------------------------------
    def _presets(self):
        return request.env["creart.quote.preset"].sudo().search([("active", "=", True)])

    def _render_form(self, error=None, post=None):
        company = request.env["res.company"].sudo().search([], limit=1)
        return request.render("crm_extended_3D.quote_request", {
            "presets": self._presets(), "error": error, "post": post or {},
            "company": company, "logo": "/logo.png?company=%s" % company.id, "csrf": request.csrf_token(),
        })

    @http.route("/cotizar", type="http", auth="public", sitemap=False)
    def request_form(self, **kw):
        return self._render_form()

    @http.route("/cotizar/enviar", type="http", auth="public", methods=["POST"], sitemap=False)
    def request_send(self, **post):
        if post.get("website_url"):  # señuelo anti-spam
            return request.redirect("/cotizar/gracias")
        contact = (post.get("contact_name") or "").strip()[:120]
        phone = "".join(ch for ch in (post.get("phone") or "") if ch.isdigit() or ch in "+ -()")[:25]
        email = (post.get("email_from") or "").strip()[:120]
        description = (post.get("description") or "").strip()[:2000]
        need_date = (post.get("need_date") or "").strip()[:10]
        try:
            qty = min(max(int(float(post.get("units") or 1)), 1), 1000)
        except ValueError:
            qty = 1
        if not contact or sum(ch.isdigit() for ch in phone) < 10:
            return self._render_form(
                _("Escribe tu nombre y un teléfono de 10 dígitos para poder contactarte."), post)
        preset = self._presets().filtered(lambda p: str(p.id) == str(post.get("preset_id")))[:1]
        preset_name = preset.name or _("A la medida")
        low = high = 0.0
        if preset and preset.price_unit:
            spread = (preset.range_percent or 0.0) / 100.0
            low = round(preset.price_unit * qty * (1 - spread), 2)
            high = round(preset.price_unit * qty * (1 + spread), 2)
        lines = [
            _("Solicitud recibida desde el formulario web."),
            _("Tipo de pieza: %s", preset_name),
            _("Piezas: %s", qty),
        ]
        if need_date:
            lines.append(_("Lo necesita para: %s", need_date))
        if high:
            lines.append(_("Estimado mostrado al cliente: %(low)s a %(high)s (IVA incluido)",
                           low=money0(low), high=money0(high)))
        lines += ["", description]
        try:
            lead = request.env["crm.lead"].sudo().create({
                "name": "%s · %s · %s" % (_("Solicitud web"), preset_name, contact),
                "type": "opportunity", "contact_name": contact, "phone": phone,
                "email_from": email or False, "units": qty,
                "expected_revenue": (low + high) / 2.0 if high else 0.0,
                "description": plaintext2html("\n".join(lines)),
            })
        except (UserError, ValidationError):
            request.env.cr.rollback()
            return self._render_form(_("No pudimos registrar tu solicitud. Inténtalo de nuevo."), post)
        request.session["creart_quote_ref"] = {
            "ref": lead.lead_sequence or "", "low": low, "high": high,
        }
        return request.redirect("/cotizar/gracias")

    @http.route("/cotizar/gracias", type="http", auth="public", sitemap=False)
    def request_thanks(self, **kw):
        info = request.session.get("creart_quote_ref") or {}
        company = request.env["res.company"].sudo().search([], limit=1)
        return request.render("crm_extended_3D.quote_thanks", {
            "info": info, "company": company, "logo": "/logo.png?company=%s" % company.id, "money": money0,
        })
