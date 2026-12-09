# -*- coding: utf-8 -*-
"""Bitácora de envíos: cada correo o WhatsApp que sale a un cliente queda como nota en el chatter.

* Mensajes masivos: en el contacto y en sus pólizas vigentes.
* Recordatorios / recibos de pago (plantillas sobre la cuota): en la póliza y en el contacto.
* Bienvenida, renovación, últimos pagos, firma (plantillas sobre la póliza): ya quedan en la póliza; copia en el contacto.
* Felicitaciones (plantillas sobre el contacto): quedan en el contacto.
* Avisos de cobranza por WhatsApp (marcados como enviados) y WhatsApp abiertos desde el portal: en la póliza / cuota / contacto.
"""

from markupsafe import Markup, escape

from odoo import _, api, models

CHANNELS = {
    "email": ("📧", "Correo enviado"),
    "whatsapp": ("💬", "WhatsApp enviado"),
}


def _text_html(text):
    return Markup("<br/>").join(escape(line) for line in (text or "").splitlines())


class MailThreadSentLog(models.AbstractModel):
    _inherit = "mail.thread"

    def _ins_log_sent(self, channel, subject="", body="", recipient="", origin="", author=None, body_is_html=True):
        """Nota interna «Correo / WhatsApp enviado» en cada registro (no se manda a nadie)."""
        if not self:
            return
        icon, label = CHANNELS.get(channel, ("✉️", "Mensaje enviado"))
        head = Markup("<p><b>%s %s</b>") % (icon, _(label))
        if recipient:
            head += Markup(" a %s") % recipient
        if origin:
            head += Markup(" · <i>%s</i>") % origin
        head += Markup("</p>")
        parts = [head]
        if subject:
            parts.append(Markup("<p><b>%s:</b> %s</p>") % (_("Asunto"), subject))
        if body:
            content = Markup(body) if body_is_html else _text_html(body)
            parts.append(Markup('<blockquote style="border-left:3px solid #d9d4ee;margin:4px 0;padding-left:10px">%s</blockquote>') % content)
        author_id = (author or self.env.user.partner_id).id
        for record in self:
            record.sudo().message_post(
                body=Markup("").join(parts), message_type="comment", subtype_xmlid="mail.mt_note",
                author_id=author_id,
            )

    @api.model
    def _ins_mirror_messages(self, messages, targets, origin=""):
        """Copia (como nota) en ``targets`` los mensajes que salieron por correo desde otro registro."""
        for msg in messages:
            recipients = ", ".join(p.email or p.name for p in msg.partner_ids if p.email or p.name)
            targets._ins_log_sent("email", msg.subject or "", str(msg.body or ""), recipient=recipients,
                                  origin=origin, author=msg.author_id or None)


class InsurancePolicySentLog(models.Model):
    _inherit = "insurance.policy"

    def message_post_with_source(self, source_ref, *args, **kwargs):
        messages = super().message_post_with_source(source_ref, *args, **kwargs)
        if self.env.context.get("ins_no_mirror"):
            return messages
        for policy in self:
            mine = messages.filtered(lambda m: m.model == policy._name and m.res_id == policy.id)
            if mine and policy.partner_id:
                self._ins_mirror_messages(mine, policy.partner_id, origin=_("Póliza %s") % (policy.name or ""))
        return messages


class InsuranceInstallmentSentLog(models.Model):
    _inherit = "insurance.installment"

    def message_post_with_source(self, source_ref, *args, **kwargs):
        messages = super().message_post_with_source(source_ref, *args, **kwargs)
        if self.env.context.get("ins_no_mirror"):
            return messages
        for line in self:
            mine = messages.filtered(lambda m: m.model == line._name and m.res_id == line.id)
            if mine and line.policy_id:
                origin = _("Cuota %s de la póliza %s") % (line.number or "", line.policy_id.name or "")
                line.policy_id._ins_mirror_messages(mine, line.policy_id, origin=origin)
                if line.partner_id:
                    line.policy_id._ins_mirror_messages(mine, line.partner_id, origin=origin)
        return messages
