"""Cotización para el cliente: enlace público (sin costos ni márgenes) y presets de estimado."""

import uuid

from odoo import fields, models, _

QUOTE_VALID_DAYS = 15


class CrmLeadQuote(models.Model):
    _inherit = "crm.lead"

    quote_token = fields.Char(string="Código de cotización", copy=False, index=True, readonly=True)
    quote_date = fields.Date(string="Fecha de cotización", copy=False, readonly=True)

    def action_generate_quote_link(self):
        today = fields.Date.context_today(self)
        for lead in self:
            if not lead.quote_token:
                lead.quote_token = uuid.uuid4().hex
            lead.quote_date = today
            lead.message_post(
                body=_("Se generó el enlace de cotización para el cliente (vigencia %s días).", QUOTE_VALID_DAYS),
                message_type="comment", subtype_xmlid="mail.mt_note",
            )
        return True

    def action_revoke_quote_link(self):
        for lead in self:
            lead.quote_token = False
            lead.message_post(
                body=_("Se desactivó el enlace de cotización."),
                message_type="comment", subtype_xmlid="mail.mt_note",
            )
        return True

    def _get_quote_url(self, base):
        self.ensure_one()
        return "%s/cotizacion/%s" % (base.rstrip("/"), self.quote_token) if self.quote_token else ""


class CreartQuotePreset(models.Model):
    _name = "creart.quote.preset"
    _description = "Tipo de pieza para estimado en la solicitud web"
    _order = "sequence, id"

    name = fields.Char(string="Tipo de pieza", required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    price_unit = fields.Float(
        string="Precio por pieza (IVA incluido)",
        help="Precio de referencia por pieza que verá el cliente. Déjalo en 0 si ese tipo se cotiza siempre a la medida.",
    )
    range_percent = fields.Float(
        string="Variación del rango (%)", default=15.0,
        help="El cliente verá un rango: precio × piezas, menos y más este porcentaje.",
    )
    note = fields.Char(string="Descripción para el cliente")
