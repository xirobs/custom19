# -*- coding: utf-8 -*-
"""Portal: administrar las etapas (columnas) de CRM, Emisiones, Trámites, Rehabilitaciones y Siniestros.
Lo mismo que en la plataforma: renombrar, reordenar, plegar, crear y eliminar."""

from odoo import _, api, models
from odoo.exceptions import UserError

from .insurance_board_column import BOARD_STATES

STAGE_BOARDS = {
    # tablero: (bloque de permisos, título, url del tablero)
    "crm": ("crm", "CRM", "/equipo/crm"),
    "emission": ("emission", "Emisiones", "/equipo/emisiones"),
    "procedure": ("procedure", "Trámites", "/equipo/tramites"),
    "rehab": ("rehab", "Rehabilitaciones", "/equipo/tramites"),
    "claim": ("claim", "Siniestros y hospitalizaciones", "/equipo/siniestros"),
}


class InsuranceTeamPortalStages(models.AbstractModel):
    _inherit = "insurance.team.portal"

    @api.model
    def stage_board_info(self, board):
        if board not in STAGE_BOARDS:
            raise UserError(_("Tablero no válido."))
        block, title, url = STAGE_BOARDS[board]
        self._check(block)
        return {"board": board, "title": title, "url": url,
                "functions": BOARD_STATES.get(board, []), "is_crm": board == "crm"}

    @api.model
    def stage_list(self, board):
        self.stage_board_info(board)
        if board == "crm":
            Stage = self.env["crm.stage"].sudo()
            stages = Stage.search([("insurance_stage", "=", True)]) | Stage._insurance_stages()
            stages = stages.sorted(lambda st: (st.sequence, (st.name or "").lower(), st.id))
            counts = dict((g[0].id, g[1]) for g in self.env["crm.lead"].sudo()._read_group(
                [("is_insurance_opportunity", "=", True), ("type", "=", "opportunity")], ["stage_id"], ["__count"]) if g[0])
            return [(st, counts.get(st.id, 0)) for st in stages]
        cols = self.board_columns(board)
        return [(col, len(dict(col._records()).get(col, []))) for col in cols]

    def _stage_records(self, board):
        if board == "crm":
            return self.env["crm.stage"].sudo().browse([st.id for st, _n in self.stage_list(board)])
        return self.board_columns(board)

    @api.model
    def stage_save(self, board, post):
        records = self._stage_records(board)
        for rec in records:
            name = " ".join((post.get("name_%s" % rec.id) or "").split())
            vals = {}
            if name and name != rec.name:
                vals["name"] = name
            fold = bool(post.get("fold_%s" % rec.id))
            if fold != rec.fold:
                vals["fold"] = fold
            if board == "crm":
                won = bool(post.get("won_%s" % rec.id))
                if won != rec.is_won:
                    vals["is_won"] = won
            if vals:
                rec.write(vals)
        return True

    @api.model
    def stage_add(self, board, post):
        info = self.stage_board_info(board)
        name = " ".join((post.get("new_name") or "").split())
        if not name:
            raise UserError(_("Escribe el nombre de la etapa."))
        records = self._stage_records(board)
        seq = (max(records.mapped("sequence") or [0])) + 10
        if board == "crm":
            return self.env["crm.stage"].sudo().create({
                "name": name, "sequence": seq, "insurance_stage": True, "is_won": bool(post.get("new_won"))})
        func = post.get("new_state")
        if func not in dict(info["functions"]):
            raise UserError(_("Elige cómo funciona la etapa nueva."))
        return self.env["insurance.board.column"].sudo().create(
            {"board": board, "name": name, "state": func, "sequence": seq})

    @api.model
    def stage_reorder(self, board, stage_id, direction):
        records = self._stage_records(board)
        if board == "crm":
            records = records.sorted(lambda r: (r.sequence, (r.name or "").lower(), r.id))
        else:
            records = records.sorted(lambda r: (r.sequence, r.id))
        ids = records.ids
        if stage_id not in ids:
            raise UserError(_("Etapa no válida."))
        i = ids.index(stage_id)
        j = i - 1 if direction == "up" else i + 1
        if 0 <= j < len(ids):
            ids[i], ids[j] = ids[j], ids[i]
        for pos, rid in enumerate(ids):
            rec = records.browse(rid)
            if rec.sequence != (pos + 1) * 10:
                rec.sequence = (pos + 1) * 10
        return True

    @api.model
    def stage_delete(self, board, stage_id):
        records = self._stage_records(board)
        rec = records.filtered(lambda r: r.id == stage_id)
        if not rec:
            raise UserError(_("Etapa no válida."))
        if len(records) <= 1:
            raise UserError(_("El tablero necesita al menos una etapa."))
        name = rec.name
        rec.unlink()
        return name
