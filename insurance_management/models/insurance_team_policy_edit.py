# -*- coding: utf-8 -*-
"""Portal: modificar y eliminar (o cancelar) una póliza desde su ficha, igual que en la plataforma."""

import logging

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import MissingError, UserError

_logger = logging.getLogger(__name__)

EDIT_FIELDS = [
    # (campo, etiqueta, tipo)
    ("name", "Número de póliza", "char"),
    ("portal_status", "Estatus", "selection"),
    ("policy_type_id", "Ramo", "m2o"),
    ("offer_id", "Producto / plan", "m2o"),
    ("insurance_company_id", "Aseguradora", "m2o"),
    ("policy_amount", "Prima anual", "float"),
    ("insured_amount", "Suma asegurada", "float"),
    ("currency_id", "Moneda", "m2o"),
    ("premium_type", "Forma de pago", "selection"),
    ("collection_channel", "Conducto de cobro", "selection"),
    ("coll_medium", "Medio de cobro (aseguradora)", "char"),
    ("coll_bank", "Banco de cobro", "char"),
    ("emission_date", "Fecha de emisión", "date"),
    ("coverage_start_date", "Inicio de vigencia", "date"),
    ("coverage_end_date", "Fin de vigencia", "date"),
]


class InsuranceTeamPortalPolicyEdit(models.AbstractModel):
    _inherit = "insurance.team.portal"

    @api.model
    def _policy_editable(self, policy_id):
        if not self._user().ins_portal_access:
            raise MissingError(_("La póliza no existe o no está en tu cartera."))
        return self.policy_360(policy_id)["policy"]

    @api.model
    def policy_edit_fields(self):
        return [(f, label, kind) for f, label, kind in EDIT_FIELDS if f in self.env["insurance.policy"]._fields]

    @staticmethod
    def _show(policy, field):
        value = policy[field]
        fld = policy._fields[field]
        if fld.type == "many2one":
            return value.display_name or "—"
        if fld.type == "selection":
            return dict(fld._description_selection(policy.env)).get(value) or "—"
        if fld.type == "date":
            return value.strftime("%d/%m/%Y") if value else "—"
        if fld.type in ("float", "monetary"):
            return "{:,.2f}".format(value or 0.0)
        return value or "—"

    @api.model
    def policy_update(self, policy_id, post):
        policy = self._policy_editable(policy_id)
        Policy = self.env["insurance.policy"]
        vals = {}
        for field, _label, kind in self.policy_edit_fields():
            if field not in post:
                continue
            raw = (post.get(field) or "").strip()
            if kind == "char":
                if field == "name" and not raw:
                    raise UserError(_("El número de póliza no puede quedar vacío."))
                vals[field] = raw or False
            elif kind == "float":
                vals[field] = self._float(raw)
            elif kind == "m2o":
                vals[field] = self._int(raw) or False
            elif kind == "date":
                vals[field] = fields.Date.to_date(raw) if raw else False
            elif kind == "selection":
                options = dict(Policy._fields[field]._description_selection(self.env))
                if raw in options:
                    vals[field] = raw
        if vals.get("name") and Policy.sudo().search_count([("name", "=", vals["name"]), ("id", "!=", policy.id)]):
            raise UserError(_("Ya existe otra póliza con el número %s.") % vals["name"])
        # el estatus del portal manda el estado de la póliza
        if vals.get("portal_status") == "cancelled" and policy.state != "cancelled":
            vals["state"] = "cancelled"
        elif vals.get("portal_status") in ("in_force", "extended") and policy.state in ("cancelled", "draft"):
            vals["state"] = "confirmed"
        before = {f: self._show(policy, f) for f, _l, _k in self.policy_edit_fields() if f in vals}
        if vals:
            policy.write(vals)
        changes = [(label, before[f], self._show(policy, f)) for f, label, _k in self.policy_edit_fields()
                   if f in before and before[f] != self._show(policy, f)]
        # contratante: nombre, teléfono y correo
        partner = policy.partner_id
        pvals = {}
        for key, field in (("partner_name", "name"), ("partner_phone", "phone"), ("partner_email", "email")):
            if key in post and field in partner._fields:
                new = (post.get(key) or "").strip()
                if field == "name" and not new:
                    continue
                if new != (partner[field] or ""):
                    pvals[field] = new or False
        if partner and pvals:
            partner.sudo().write(pvals)
            changes.append((_("Contratante"), "", ", ".join(str(v or "—") for v in pvals.values())))
        if changes:
            lines = Markup("").join(Markup("<li>%s: %s → %s</li>") % (label, old or "—", new) for label, old, new in changes)
            policy.message_post(body=Markup("<p><b>%s</b></p><ul>%s</ul>") % (_("Datos modificados"), lines),
                                author_id=self._author().id, subtype_xmlid="mail.mt_note")
        return policy

    @api.model
    def policy_remove(self, policy_id, mode):
        policy = self._policy_editable(policy_id)
        name = policy.name or _("sin número")
        if mode == "cancel":
            policy.write({"state": "cancelled", "portal_status": "cancelled"})
            policy.message_post(body=_("Póliza marcada como cancelada por %s.") % self._user().name,
                                author_id=self._author().id, subtype_xmlid="mail.mt_note")
            return _("Póliza %s marcada como cancelada.") % name
        if mode != "delete":
            raise UserError(_("Operación no válida."))
        linked = self._policy_linked(policy)
        if linked:
            raise UserError(
                _("No se puede eliminar la póliza %(name)s porque tiene %(what)s. "
                  "Puedes marcarla como cancelada para que deje de contar.") % {"name": name, "what": ", ".join(linked)})
        try:
            with self.env.cr.savepoint():
                policy.sudo().with_context(active_test=False).unlink()
        except Exception as err:  # noqa: BLE001 — registros ligados (trámites, siniestros, comisiones…)
            _logger.info("No se pudo eliminar la póliza %s: %s", name, err)
            raise UserError(
                _("No se puede eliminar la póliza %s porque tiene información ligada. "
                  "Puedes marcarla como cancelada para que deje de contar.") % name) from None
        return _("Póliza %s eliminada.") % name

    @api.model
    def _policy_linked(self, policy):
        """Trámites, siniestros, comisiones u oportunidades que se perderían al borrar la póliza."""
        linked = []
        for label, model, fld in ((_("trámites"), "insurance.procedure", "policy_id"),
                                  (_("siniestros / hospitalizaciones"), "insurance.claim", "policy_id"),
                                  (_("comisiones"), "insurance.commission", "policy_id"),
                                  (_("renovaciones"), "insurance.policy", "origin_policy_id")):
            if model in self.env and fld in self.env[model]._fields:
                n = self.env[model].sudo().with_context(active_test=False).search_count([(fld, "=", policy.id)])
                if n:
                    linked.append("%s %s" % (n, label))
        return linked


class InsurancePolicySafeDelete(models.Model):
    _inherit = "insurance.policy"

    def unlink(self):
        """Igual en la plataforma y en el portal: no se borra una póliza con trámites, siniestros o comisiones."""
        if not self.env.context.get("insurance_force_delete"):
            Portal = self.env["insurance.team.portal"]
            for policy in self:
                linked = Portal._policy_linked(policy)
                if linked:
                    raise UserError(
                        _("No se puede eliminar la póliza %(name)s porque tiene %(what)s. "
                          "Puedes marcarla como cancelada para que deje de contar.")
                        % {"name": policy.name or _("sin número"), "what": ", ".join(linked)})
        return super().unlink()
