# -*- coding: utf-8 -*-
"""Etapas del CRM de seguros: una sola lista para la plataforma (tablero «Oportunidades de seguros») y el portal.

* ``insurance_stage`` marca las etapas del CRM de seguros. El tablero de la plataforma y el portal muestran
  exactamente esas etapas (más cualquier etapa que tenga oportunidades de seguros, para no esconder ninguna).
* Una columna creada desde el tablero de seguros queda marcada sola.
* Borrar una etapa ya no da error: sus oportunidades (también las perdidas / archivadas) pasan a la etapa
  anterior del CRM de seguros (o la siguiente si era la primera) y queda nota en cada una.
"""

from odoo import _, api, fields, models


class CrmStageInsurance(models.Model):
    _inherit = "crm.stage"

    insurance_stage = fields.Boolean(
        string="CRM de seguros", index=True,
        default=lambda self: bool(self.env.context.get("insurance_crm")),
        help="Se muestra en el tablero «Oportunidades de seguros» de la plataforma y en el CRM del portal.")

    @api.model
    def _insurance_stages(self):
        """Etapas del CRM de seguros en el orden del tablero (secuencia, nombre)."""
        Lead = self.env["crm.lead"].sudo()
        used = Lead.search([("is_insurance_opportunity", "=", True), ("type", "=", "opportunity")]).mapped("stage_id")
        stages = self.sudo().search([("insurance_stage", "=", True)]) | used
        return stages.sorted(lambda st: (st.sequence, (st.name or "").lower(), st.id))

    def unlink(self):
        Lead = self.env["crm.lead"].sudo().with_context(active_test=False)
        leaving = self
        for stage in self:
            leads = Lead.search([("stage_id", "=", stage.id)])
            if not leads:
                continue
            pool = self.sudo().search([("id", "not in", leaving.ids)])
            if stage.insurance_stage or any(leads.mapped("is_insurance_opportunity")):
                pool = pool.filtered("insurance_stage") or pool
            before = pool.filtered(lambda st: (st.sequence, st.id) < (stage.sequence, stage.id) and not st.is_won)
            target = (before.sorted(lambda st: (st.sequence, st.id))[-1:]
                      or pool.filtered(lambda st: not st.is_won).sorted(lambda st: (st.sequence, st.id))[:1]
                      or pool[:1])
            if not target:
                continue   # era la única etapa: Odoo avisará
            leads.with_context(mail_notrack=True).write({"stage_id": target.id})
            for lead in leads:
                lead.message_post(body=_("La etapa «%(old)s» se eliminó; la oportunidad pasó a «%(new)s».")
                                  % {"old": stage.name, "new": target.name}, subtype_xmlid="mail.mt_note")
        return super().unlink()


class CrmLeadInsuranceStages(models.Model):
    _inherit = "crm.lead"

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        if self.env.context.get("insurance_crm"):
            # tablero de seguros: las mismas columnas que el portal
            ids = set(stages.ids) | set(self.env["crm.stage"]._insurance_stages().ids)
            return stages.browse(stages.sudo()._search([("id", "in", list(ids))], order=stages._order))
        return super()._read_group_stage_ids(stages, domain)
