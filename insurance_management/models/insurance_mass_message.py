# -*- coding: utf-8 -*-
"""Mensajes masivos: comunicados por correo a la cartera (uno por cliente, nadie ve a los demás)."""

import re
from email.utils import formataddr

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def text_to_html(text):
    """Texto escrito en el portal → HTML sencillo (párrafos, saltos de línea, ligas, **negritas**)."""
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text or "") if b.strip()]
    out = []
    for block in blocks:
        html = str(escape(block))
        html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html)
        html = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', html)
        out.append("<p>%s</p>" % html.replace("\n", "<br/>"))
    return Markup("".join(out))


class InsuranceMassMessage(models.Model):
    _name = "insurance.mass.message"
    _description = "Mensaje masivo"
    _order = "create_date desc, id desc"

    name = fields.Char(string="Asunto", required=True)
    body_text = fields.Text(string="Mensaje (texto)")
    body_html = fields.Html(string="Mensaje", sanitize=True)
    channel = fields.Selection([("email", "Correo"), ("whatsapp", "WhatsApp")], default="email", required=True)
    attachment_ids = fields.Many2many("ir.attachment", string="Adjuntos")
    partner_ids = fields.Many2many("res.partner", string="Destinatarios")
    filter_label = fields.Char(string="Filtro usado")
    user_id = fields.Many2one("res.users", string="Enviado por", default=lambda self: self.env.user, index=True)
    state = fields.Selection([("draft", "Borrador"), ("sent", "Enviado")], default="draft", required=True, index=True)
    sent_date = fields.Datetime(string="Fecha de envío")
    recipient_count = fields.Integer(string="N.º de destinatarios", compute="_compute_counts")
    mail_ids = fields.One2many("mail.mail", "insurance_mass_message_id", string="Correos")
    mail_sent_count = fields.Integer(string="Enviados", compute="_compute_counts")
    mail_pending_count = fields.Integer(string="En cola", compute="_compute_counts")
    mail_failed_count = fields.Integer(string="Con error", compute="_compute_counts")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)

    @api.depends("partner_ids", "mail_ids.state")
    def _compute_counts(self):
        for msg in self:
            msg.recipient_count = len(msg.partner_ids)
            mails = msg.mail_ids
            msg.mail_sent_count = len(mails.filtered(lambda m: m.state in ("sent", "received")))
            msg.mail_pending_count = len(mails.filtered(lambda m: m.state == "outgoing"))
            msg.mail_failed_count = len(mails.filtered(lambda m: m.state in ("exception", "cancel")))
            if msg.state == "sent" and not mails:
                # los correos ya enviados pudieron borrarse; se cuentan como enviados
                msg.mail_sent_count = msg.recipient_count

    # ------------------------------------------------------------------ armado
    @staticmethod
    def _first_name(partner):
        if "insurance_nickname" in partner._fields and partner.insurance_nickname:
            return partner.insurance_nickname
        return ((partner.name or "").strip().split(" ") or [""])[0].title()

    def _render_for(self, partner):
        """Cuerpo del correo para un cliente: {nombre} se cambia por su nombre."""
        self.ensure_one()
        body = str(self.body_html or "")
        body = body.replace("{nombre}", str(escape(self._first_name(partner))))
        body = body.replace("{nombre_completo}", str(escape(partner.name or "")))
        company = self.company_id or self.env.company
        footer = Markup(
            '<hr style="border:0;border-top:1px solid #e6e1f5;margin:24px 0 12px"/>'
            '<p style="color:#5e5a78;font-size:12px">%s%s</p>'
        ) % (company.name or "", Markup(" · %s") % company.phone if company.phone else "")
        return Markup(
            '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#1e1b3a;'
            'max-width:640px">%s%s</div>'
        ) % (Markup(body), footer)

    def _email_from(self):
        company = self.company_id or self.env.company
        user = self.user_id
        if company.email:
            return formataddr((company.name or "", company.email))
        if user.email:
            return formataddr((user.name or "", user.email))
        return False

    @api.model
    def valid_email(self, email):
        return bool(email and EMAIL_RE.match(email.strip()))

    def action_send(self):
        """Un correo por cliente (sin copias visibles); salen por la cola de correo de Odoo."""
        Mail = self.env["mail.mail"].sudo()
        for msg in self:
            if msg.state == "sent":
                raise UserError(_("Este mensaje ya se envió."))
            if not msg.name or not (msg.body_html or "").strip():
                raise UserError(_("Escribe el asunto y el mensaje."))
            email_from = msg._email_from()
            if not email_from:
                raise UserError(_("Falta el correo de la empresa (Ajustes › Empresa) para enviar los comunicados."))
            partners = msg.partner_ids.filtered(lambda p: self.valid_email(p.email))
            if not partners:
                raise UserError(_("Ninguno de los clientes elegidos tiene un correo válido."))
            vals = []
            for partner in partners:
                vals.append({
                    "subject": msg.name,
                    "body_html": msg._render_for(partner),
                    "email_from": email_from,
                    "email_to": formataddr((partner.name or "", partner.email.strip())),
                    "attachment_ids": [(6, 0, msg.attachment_ids.ids)],
                    "auto_delete": False,
                    "insurance_mass_message_id": msg.id,
                })
            Mail.create(vals)
            # bitácora: nota en el contacto y en sus pólizas vigentes
            Policy = self.env["insurance.policy"].sudo()
            origin = _("Mensaje masivo")
            for partner in partners:
                policies = Policy.search([("partner_id", "=", partner.id), ("state", "=", "confirmed")])
                body = str(msg._render_for(partner))
                for target in (partner, policies):
                    target._ins_log_sent("email", msg.name, body, recipient=partner.email.strip(),
                                         origin=origin, author=msg.user_id.partner_id or None)
            msg.write({"state": "sent", "sent_date": fields.Datetime.now(), "partner_ids": [(6, 0, partners.ids)]})
        cron = self.env.ref("mail.ir_cron_mail_scheduler_action", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()
        return True


class MailMail(models.Model):
    _inherit = "mail.mail"

    insurance_mass_message_id = fields.Many2one("insurance.mass.message", index="btree_not_null", ondelete="set null")
