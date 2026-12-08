# -*- coding: utf-8 -*-
"""Trámites y siniestros: orden manual dentro de la etapa, título descriptivo y avance automático.

* ``sequence``: posición de la ficha dentro de su etapa (se acomoda arrastrando, en el portal y en Odoo).
* ``title``: título que dice a primera vista de qué trata el registro. Si no se escribe, se arma solo
  (trámite: «Tipo · Contratante»; siniestro: «Tipo · Afectado · Diagnóstico») y se actualiza mientras
  nadie lo haya cambiado a mano.
* Avance automático: la ficha solo avanza, nunca regresa sola.
  - Trámite: con documentos → Recabación de información; con folio de la aseguradora → Enviado a la
    aseguradora; con resultado → Terminado.
  - Siniestro: con documentos (adjuntos o del expediente) → Documentos.
"""

from odoo import _, api, fields, models

PROCEDURE_RANK = {"new": 0, "in_progress": 1, "insurer": 2, "done": 3}
CLAIM_RANK = {"draft": 0, "documents": 1, "review": 2, "authorized": 3}


class InsuranceBoardOrderMixin(models.AbstractModel):
    _name = "insurance.board.order.mixin"
    _description = "Orden manual, título y avance automático de fichas"

    _title_fields = ()
    _title_manual = True  # False: el título siempre se arma solo

    sequence = fields.Integer(string="Orden en la etapa", default=0, index=True, copy=False)
    title = fields.Char(string="Título",
                        help="De qué trata el registro. Vacío = se arma solo con el tipo y el cliente.")

    # ------------------------------------------------------------------ título
    def _auto_title(self):
        return ""

    @api.depends("title", "name")
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = rec.title or rec.name or ""

    def _fill_auto_titles(self):
        for rec in self:
            title = rec._auto_title()
            if title and rec.title != title:
                super(InsuranceBoardOrderMixin, rec.with_context(insurance_no_progress=True)).write({"title": title})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        (records if not self._title_manual else records.filtered(lambda r: not r.title))._fill_auto_titles()
        records._insurance_auto_progress()
        return records

    def write(self, vals):
        auto = self.browse()
        if not self._title_manual:
            vals = {k: v for k, v in vals.items() if k != "title"}
            if any(f in vals for f in self._title_fields):
                auto = self
        elif "title" not in vals and any(f in vals for f in self._title_fields):
            auto = self.filtered(lambda r: not r.title or r.title == r._auto_title())
        elif "title" in vals and not (vals.get("title") or "").strip():
            vals = dict(vals, title=False)
            auto = self
        res = super().write(vals)
        if auto:
            auto._fill_auto_titles()
        if not self.env.context.get("insurance_no_progress") and "state" not in vals \
                and any(f in vals for f in self._progress_fields()):
            self._insurance_auto_progress()
        return res

    def _progress_after_post(self, message):
        if message.attachment_ids and not self.env.context.get("insurance_no_progress"):
            self._insurance_auto_progress()

    # ------------------------------------------------------------------ avance
    def _progress_fields(self):
        return ()

    def _progress_target(self):
        return False

    def _progress_rank(self):
        return {}

    def _insurance_auto_progress(self):
        rank = self._progress_rank()
        for rec in self:
            if rec.state not in rank:
                continue
            target = rec._progress_target()
            if target and rank.get(target, -1) > rank[rec.state]:
                rec.with_context(insurance_no_progress=True)._insurance_progress_to(target)

    def _insurance_progress_to(self, state):
        self.write({"state": state})

    def _has_files(self):
        self.ensure_one()
        return bool(self.env["ir.attachment"].sudo().search_count(
            [("res_model", "=", self._name), ("res_id", "=", self.id)], limit=1))

    # ------------------------------------------------------------------ orden
    def insurance_place(self, position="top"):
        """Pone la ficha al principio (o al final) de su etapa."""
        for rec in self:
            others = self.search([("state", "=", rec.state), ("id", "!=", rec.id)], order="sequence", limit=1) \
                if position == "top" else \
                self.search([("state", "=", rec.state), ("id", "!=", rec.id)], order="sequence desc", limit=1)
            if position == "top":
                seq = (others.sequence - 1) if others else 0
            else:
                seq = (others.sequence + 1) if others else 0
            super(InsuranceBoardOrderMixin, rec.with_context(insurance_no_progress=True)).write({"sequence": seq})

    def insurance_resequence(self, ordered_ids):
        """Numera las fichas en el orden recibido (10, 20, 30…)."""
        by_id = {rec.id: rec for rec in self}
        step = 0
        for rid in ordered_ids:
            rec = by_id.get(int(rid))
            if rec:
                step += 10
                if rec.sequence != step:
                    super(InsuranceBoardOrderMixin, rec.with_context(insurance_no_progress=True)).write({"sequence": step})


class InsuranceProcedure(models.Model):
    _name = "insurance.procedure"
    _inherit = ["insurance.procedure", "insurance.board.order.mixin"]
    _order = "sequence, date_deadline, id desc"
    _rec_names_search = ["name", "title", "policy_number", "partner_id.name"]

    _title_fields = ("type_id", "other_name")
    _title_manual = False

    def message_post(self, **kwargs):
        message = super().message_post(**kwargs)
        self._progress_after_post(message)
        return message

    def _auto_title(self):
        """El título es lo que dice «¿Qué trámite es?» (tipo o lo escrito en «Otro») y cambia con él."""
        self.ensure_one()
        return self.display_type_name or _("Trámite")

    def _progress_fields(self):
        return ("insurer_folio", "result")

    def _progress_rank(self):
        return PROCEDURE_RANK

    def _progress_target(self):
        self.ensure_one()
        if (self.result or "").strip():
            return "done"
        if (self.insurer_folio or "").strip():
            return "insurer"
        if self._has_files():
            return "in_progress"
        return False


class InsuranceClaim(models.Model):
    _name = "insurance.claim"
    _inherit = ["insurance.claim", "insurance.board.order.mixin"]

    insurer_folio = fields.Char(string="Folio de la aseguradora", tracking=True, copy=False,
                                help="Número de reporte o folio que da la aseguradora para este siniestro.")
    _order = "sequence, occurrence_date desc, id desc"
    _rec_names_search = ["name", "title", "policy_id.name", "partner_id.name"]

    _title_fields = ("claim_type_id", "claim_kind", "member_id", "partner_id", "diagnosis")

    def message_post(self, **kwargs):
        message = super().message_post(**kwargs)
        self._progress_after_post(message)
        return message

    def _auto_title(self):
        self.ensure_one()
        if self.claim_type_id.code == "PD":
            kind = _("Hospitalización")
        else:
            kind = self.claim_type_id.name or dict(self._fields["claim_kind"].selection).get(self.claim_kind) or _("Siniestro")
        who = self.member_id.name or self.partner_id.name or ""
        parts = [kind, who, (self.diagnosis or "").strip()]
        return " · ".join(p for p in parts if p)

    def _progress_rank(self):
        return CLAIM_RANK

    def _progress_target(self):
        self.ensure_one()
        has_docs = any(d.state in ("uploaded", "signed") for d in self.document_ids)
        if has_docs or self._has_files():
            return "documents"
        return False

    def _insurance_progress_to(self, state):
        if state == "documents":
            self._generate_required_documents()
        self.write({"state": state})
        if state == "documents":
            self.message_post(body=_("La ficha pasó sola a «Documentos» porque ya tiene documentos cargados."),
                              subtype_xmlid="mail.mt_note")

    def insurance_board_move(self, state):
        """Mover desde el tablero (arrastrar o «Mover a»)."""
        for claim in self:
            if claim.state == state:
                continue
            if state == "authorized":
                claim.action_authorize()
                continue
            if claim.consumed:
                claim._reverse_coverage_consumption()
            if state == "documents":
                claim._generate_required_documents()
            claim.with_context(insurance_no_progress=True).write({"state": state})


class InsuranceDocument(models.Model):
    _inherit = "insurance.document"

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") in ("uploaded", "signed") or vals.get("attachment_ids"):
            self.mapped("claim_id")._insurance_auto_progress()
        return res
