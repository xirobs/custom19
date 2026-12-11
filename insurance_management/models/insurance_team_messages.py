# -*- coding: utf-8 -*-
"""Portal del equipo: Mensajes masivos (correo) y envío asistido por WhatsApp."""

from odoo import _, api, models
from odoo.tools import config
from odoo.exceptions import MissingError, UserError

from .insurance_mass_message import text_to_html

STATUS_FILTERS = [
    ("vigentes", "En vigor y prorrogadas"),
    ("in_force", "En vigor"),
    ("extended", "Vigor prorrogado"),
    ("cancelled", "Anuladas"),
    ("todas", "Todas"),
]


class InsuranceTeamPortalMessages(models.AbstractModel):
    _inherit = "insurance.team.portal"

    @api.model
    def _message_policy_domain(self, scope, filters):
        domain = [("partner_id", "!=", False)]
        owners = self._owner_ids(scope)
        if owners is not None:
            # lo de las personas del equipo + pólizas importadas sin asesor con usuario
            domain += ["|", ("agent_id.user_id", "in", owners), ("agent_id.user_id", "=", False)]
        status = filters.get("estatus") or "vigentes"
        if status == "vigentes":
            domain.append(("portal_status", "in", ["in_force", "extended"]))
        elif status in ("in_force", "extended", "cancelled"):
            domain.append(("portal_status", "=", status))
        if filters.get("ramo"):
            domain.append(("policy_type_id", "=", int(filters["ramo"])))
        if filters.get("producto"):
            domain.append(("offer_id", "=", int(filters["producto"])))
        if filters.get("q"):
            q = " ".join(filters["q"].split())
            domain += ["|", "|", ("partner_id.name", "ilike", q), ("name", "ilike", q), ("partner_id.email", "ilike", q)]
        return domain

    @api.model
    def message_audience(self, scope="all", filters=None):
        """Clientes (contratantes) de las pólizas que cumplen el filtro."""
        self._check("messages")
        filters = filters or {}
        policies = self.env["insurance.policy"].sudo().search(self._message_policy_domain(scope, filters))
        by_partner = {}
        for pol in policies:
            by_partner.setdefault(pol.partner_id, []).append(pol)
        Mass = self.env["insurance.mass.message"]
        rows = []
        for partner, pols in sorted(by_partner.items(), key=lambda kv: (kv[0].name or "").lower()):
            rows.append({
                "partner": partner,
                "email": (partner.email or "").strip(),
                "valid": Mass.valid_email(partner.email),
                "phone": partner._insurance_phone() or "",
                "policies": ", ".join(sorted({p.name for p in pols if p.name})),
                "products": ", ".join(sorted({(p.offer_id.name or p.policy_type_id.name or "") for p in pols} - {""})),
            })
        mail_filter = filters.get("correo")
        if mail_filter == "con":
            rows = [r for r in rows if r["valid"]]
        elif mail_filter == "sin":
            rows = [r for r in rows if not r["valid"]]
        return rows

    @api.model
    def message_save_emails(self, scope, post):
        """Guarda en el contacto los correos escritos en la lista (campos email_<id>).
        Solo clientes de la cartera visible para el usuario. Devuelve cuántos cambió."""
        self._check("messages")
        Mass = self.env["insurance.mass.message"]
        wanted = {}
        for key, value in (post or {}).items():
            if key.startswith("email_") and key[6:].isdigit():
                value = " ".join(str(value or "").split())
                if value:
                    wanted[int(key[6:])] = value
        if not wanted:
            return 0
        filters = {k: post.get(k) for k in ("ramo", "producto", "estatus", "q") if post.get(k)}
        filters.pop("q", None)
        allowed = {row["partner"].id: row["partner"] for row in self.message_audience(scope, filters)}
        bad = [v for v in wanted.values() if not Mass.valid_email(v)]
        if bad:
            raise UserError(_("Correo no válido: %s", ", ".join(bad[:3])))
        user = self._user()
        changed = 0
        for pid, email in wanted.items():
            partner = allowed.get(pid)
            if not partner or (partner.email or "").strip().lower() == email.lower():
                continue
            old = (partner.email or "").strip()
            partner.sudo().write({"email": email})
            partner.sudo().message_post(
                body=_("Correo actualizado desde Mensajes masivos: %(old)s → %(new)s", old=old or _("sin correo"), new=email),
                subtype_xmlid="mail.mt_note", author_id=user.partner_id.id)
            changed += 1
        return changed

    @api.model
    def message_catalogs(self):
        env = self.env
        return {
            "ramos": env["insurance.policy.type"].sudo().search([]),
            "productos": env["insurance.offer"].sudo().search([]),
            "estatus": STATUS_FILTERS,
        }

    @api.model
    def message_create(self, scope, post, files=None):
        self._check("messages")
        self.message_save_emails(scope, post)
        subject = " ".join((post.get("subject") or "").split())[:200]
        text = (post.get("body") or "").strip()
        if not subject or not text:
            raise UserError(_("Escribe el asunto y el mensaje."))
        filters = {k: post.get(k) for k in ("ramo", "producto", "estatus", "q") if post.get(k)}
        allowed = {row["partner"].id for row in self.message_audience(scope, filters) if row["valid"]}
        from .insurance_team_portal import request_list
        chosen = [int(x) for x in request_list(post, "partner_ids") if str(x).isdigit()]
        partner_ids = [pid for pid in chosen if pid in allowed]
        if not partner_ids:
            raise UserError(_("Marca al menos un cliente con correo válido."))
        labels = []
        cat = self.message_catalogs()
        if filters.get("ramo"):
            labels.append(cat["ramos"].browse(int(filters["ramo"])).name or "")
        if filters.get("producto"):
            labels.append(cat["productos"].browse(int(filters["producto"])).name or "")
        labels.append(dict(STATUS_FILTERS).get(filters.get("estatus") or "vigentes", ""))
        msg = self.env["insurance.mass.message"].sudo().create({
            "name": subject,
            "body_text": text,
            "body_html": text_to_html(text),
            "partner_ids": [(6, 0, partner_ids)],
            "filter_label": " · ".join(l for l in labels if l),
            "user_id": self._user().id,
        })
        attachments = self._attachments(msg, files, for_message=False)
        if attachments:
            msg.attachment_ids = [(6, 0, attachments.ids)]
        return msg

    @api.model
    def message_get(self, msg_id):
        self._check("messages")
        msg = self.env["insurance.mass.message"].sudo().browse(int(msg_id)).exists()
        if not msg:
            raise MissingError(_("El mensaje no existe."))
        owners = self._owner_ids("all")
        if owners is not None and msg.user_id.id not in owners:
            raise MissingError(_("El mensaje no existe."))
        return msg

    @api.model
    def message_send(self, msg_id):
        msg = self.message_get(msg_id)
        msg.action_send()
        return msg

    @api.model
    def message_discard(self, msg_id):
        msg = self.message_get(msg_id)
        if msg.state != "draft":
            raise UserError(_("Ya se envió; queda en el historial."))
        msg.attachment_ids.unlink()
        msg.unlink()
        return True

    @api.model
    def message_history(self, limit=50):
        self._check("messages")
        owners = self._owner_ids("all")
        domain = [] if owners is None else [("user_id", "in", owners)]
        return self.env["insurance.mass.message"].sudo().search(domain, limit=limit)

    @api.model
    def message_mail_ready(self):
        """¿Hay servidor de correo de salida y correo de la empresa?"""
        env = self.env
        server = env["ir.mail_server"].sudo().search_count([("active", "=", True)])
        return {
            "server": bool(server) or (config.get("smtp_server") or "localhost") != "localhost",
            "company_email": env.company.email or "",
        }
