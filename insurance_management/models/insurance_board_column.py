# -*- coding: utf-8 -*-
"""Etapas (columnas) configurables de los tableros: Emisiones, Trámites, Rehabilitaciones y Siniestros.

Cada columna «funciona como» uno de los estados internos (``state``) que usan las reglas del sistema
(avance automático, documentos, fechas…). Así se puede renombrar, reordenar, plegar, crear y eliminar
columnas sin romper esas reglas, y la plataforma y el portal muestran exactamente las mismas.

* Al mover una ficha a una columna, el registro toma el estado de esa columna.
* Si una regla cambia el estado (p. ej. al subir documentos), la ficha pasa a la columna de ese estado.
* Al eliminar una columna, sus fichas pasan a la columna anterior (o la siguiente); si era la única con ese
  estado, la columna que las recibe también agrupa ese estado (``extra_states``) para que nada se pierda.
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .insurance_team import EMISSION_STAGES, PROCEDURE_STATES

CLAIM_STATES = [
    ("draft", "Aviso"), ("documents", "Documentos"), ("review", "En evaluación"), ("authorized", "Autorizado"),
    ("paid", "Pagado / reembolsado"), ("rejected", "Rechazado"), ("closed", "Cerrado"),
]
REHAB_STATES = [
    ("new", "Nueva"), ("in_progress", "Recabando información"), ("insurer", "En la aseguradora"),
    ("done", "Terminada"), ("cancelled", "Cancelada"),
]
BOARD_STATES = {
    "emission": EMISSION_STAGES,
    "procedure": PROCEDURE_STATES,
    "rehab": REHAB_STATES,
    "claim": CLAIM_STATES,
}
FOLDED = {"procedure": ("cancelled",), "rehab": ("cancelled",), "claim": ("paid", "rejected", "closed")}
BOARD_LABELS = [("emission", "Emisiones"), ("procedure", "Trámites"), ("rehab", "Rehabilitaciones"),
                ("claim", "Siniestros y hospitalizaciones")]


class InsuranceBoardColumn(models.Model):
    _name = "insurance.board.column"
    _description = "Etapa de tablero"
    _order = "board, sequence, id"

    name = fields.Char(string="Etapa", required=True)
    board = fields.Selection(BOARD_LABELS, string="Tablero", required=True, index=True,
                             default=lambda self: self.env.context.get("board_column_board") or "procedure")
    state = fields.Char(string="Funciona como", required=True,
                        default=lambda self: self._default_state(),
                        help="Estado interno que toma la ficha al entrar a esta columna.")
    extra_states = fields.Char(string="También agrupa", help="Estados de columnas eliminadas que se muestran aquí.")
    sequence = fields.Integer(default=10)
    fold = fields.Boolean(string="Plegada", help="Plegada en la plataforma; en el portal muestra solo lo reciente.")
    state_label = fields.Char(string="Función", compute="_compute_state_label")

    @api.model
    def _default_state(self):
        board = self.env.context.get("board_column_board") or "procedure"
        return BOARD_STATES[board][0][0]

    @api.depends("board", "state")
    def _compute_state_label(self):
        for col in self:
            col.state_label = dict(BOARD_STATES.get(col.board, [])).get(col.state, col.state)

    @api.constrains("board", "state")
    def _check_state(self):
        for col in self:
            if col.state not in dict(BOARD_STATES.get(col.board, [])):
                raise UserError(_("La función «%s» no existe en este tablero.") % col.state)

    # ------------------------------------------------------------------ consultas
    def _states(self):
        self.ensure_one()
        return [self.state] + [s for s in (self.extra_states or "").split(",") if s]

    @api.model
    def board_columns(self, board):
        self.sudo()._ensure_defaults(board)
        return self.sudo().search([("board", "=", board)])

    @api.model
    def column_for(self, board, state):
        if not state:
            return self.browse()
        cols = self.board_columns(board)
        return cols.filtered(lambda c: c.state == state)[:1] or cols.filtered(lambda c: state in c._states())[:1]

    @api.model
    def _ensure_defaults(self, board=None):
        """Crea la columna de cada estado que todavía no tenga ninguna (primera vez y estados nuevos)."""
        for b in ([board] if board else BOARD_STATES):
            existing = self.with_context(active_test=False).search([("board", "=", b)])
            covered = {s for col in existing for s in col._states()}
            seq = max(existing.mapped("sequence") or [0])
            for i, (key, label) in enumerate(BOARD_STATES[b]):
                if key in covered:
                    continue
                seq = (i + 1) * 10 if not existing else seq + 10
                self.create({"board": b, "state": key, "name": label, "sequence": seq,
                             "fold": key in FOLDED.get(b, ())})

    def _records(self):
        """Fichas que están en estas columnas."""
        out = []
        for col in self:
            model, field = BOARD_FIELDS[col.board]
            domain = [(field, "=", col.id)]
            if col.board == "procedure":
                domain.append(("is_rehab", "=", False))
            elif col.board == "rehab":
                domain.append(("is_rehab", "=", True))
            out.append((col, self.env[model].sudo().with_context(active_test=False).search(domain)))
        return out

    # ------------------------------------------------------------------ eliminar
    def unlink(self):
        for col, records in self._records():
            siblings = self.sudo().search([("board", "=", col.board), ("id", "not in", self.ids)])
            if not siblings:
                raise UserError(_("El tablero necesita al menos una etapa."))
            # la anterior que no esté plegada (Cancelado, Cerrado… no reciben fichas abiertas)
            open_sib = siblings.filtered(lambda c: not c.fold) or siblings
            before = open_sib.filtered(lambda c: (c.sequence, c.id) < (col.sequence, col.id))
            target = before[-1:] or open_sib[:1]
            orphan = [s for s in col._states() if not any(s in c._states() for c in siblings)]
            if orphan:
                target.extra_states = ",".join([s for s in (target.extra_states or "").split(",") if s] + orphan)
            if records:
                model, field = BOARD_FIELDS[col.board]
                records.with_context(board_column_keep_state=True).write({field: target.id})
        return super().unlink()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if "sequence" not in vals and vals.get("board"):
                last = self.search([("board", "=", vals["board"])], order="sequence desc", limit=1)
                vals["sequence"] = (last.sequence or 0) + 10
        cols = super().create(vals_list)
        for col, vals in zip(cols, vals_list):
            if not self.env.context.get("board_column_no_place"):
                col._place_after_same_state()
        return cols

    def _place_after_same_state(self):
        """Una etapa nueva queda justo después de la última que funciona igual (no al final, tras «Cancelado»)."""
        self.ensure_one()
        cols = self.search([("board", "=", self.board)]).sorted(lambda c: (c.sequence, c.id))
        same = cols.filtered(lambda c: c != self and c.state == self.state)
        if not same:
            return
        order = [c for c in cols if c != self]
        anchor = order.index(same[-1])
        order.insert(anchor + 1, self)
        for pos, c in enumerate(order):
            if c.sequence != (pos + 1) * 10:
                c.sequence = (pos + 1) * 10


BOARD_FIELDS = {
    "emission": ("insurance.policy", "emission_column_id"),
    "procedure": ("insurance.procedure", "board_column_id"),
    "rehab": ("insurance.procedure", "board_column_id"),
    "claim": ("insurance.claim", "board_column_id"),
}


class _BoardColumnMixin(models.AbstractModel):
    """Lógica común: columna calculada desde el estado y estado tomado de la columna."""
    _name = "insurance.board.column.mixin"
    _description = "Columna de tablero (mixin)"

    _board_state_field = "state"
    _board_column_field = "board_column_id"

    def _board_name(self):
        return "procedure"

    def _board_compute_columns(self):
        Column = self.env["insurance.board.column"].sudo()
        cfield, sfield = self._board_column_field, self._board_state_field
        for rec in self:
            state = rec[sfield]
            col = rec[cfield]
            if col and col.board == rec._board_name() and state in col._states():
                rec[cfield] = col
            else:
                rec[cfield] = Column.column_for(rec._board_name(), state) if state else False

    def _board_group_expand(self, columns, domain):
        board = self.env.context.get("board_column_board")
        if not board:
            boards = set(columns.mapped("board")) or {self._board_name()}
        else:
            boards = {board}
        Column = self.env["insurance.board.column"].sudo()
        for b in boards:
            Column._ensure_defaults(b)
        return columns.browse(Column.search(["|", ("id", "in", columns.ids), ("board", "in", list(boards))]).ids)

    def _board_split_vals(self, vals):
        """Si se escribe la columna, el estado se toma de ella (salvo al reacomodar por eliminar columna)."""
        cfield, sfield = self._board_column_field, self._board_state_field
        if not vals.get(cfield) or self.env.context.get("board_column_keep_state"):
            return None
        col = self.env["insurance.board.column"].sudo().browse(vals[cfield])
        return col if col.exists() else None


class InsuranceProcedureColumns(models.Model):
    _name = "insurance.procedure"
    _inherit = ["insurance.procedure", "insurance.board.column.mixin"]

    board_column_id = fields.Many2one(
        "insurance.board.column", string="Etapa", compute="_compute_board_column_id", store=True, readonly=False,
        index=True, group_expand="_board_group_expand", tracking=True, copy=False,
        domain="[('board', '=', 'rehab' if is_rehab else 'procedure')]")

    def _board_name(self):
        return "rehab" if self[:1].is_rehab else "procedure"

    @api.depends("state", "is_rehab")
    def _compute_board_column_id(self):
        for rec in self:
            rec._board_compute_columns()

    def write(self, vals):
        col = self._board_split_vals(vals)
        if col and "state" not in vals:
            for rec in self:
                rec_vals = dict(vals)
                if rec[self._board_state_field] not in col._states():
                    rec_vals["state"] = col.state
                super(InsuranceProcedureColumns, rec).write(rec_vals)
            return True
        return super().write(vals)


class InsuranceClaimColumns(models.Model):
    _name = "insurance.claim"
    _inherit = ["insurance.claim", "insurance.board.column.mixin"]

    board_column_id = fields.Many2one(
        "insurance.board.column", string="Etapa", compute="_compute_board_column_id", store=True, readonly=False,
        index=True, group_expand="_board_group_expand", tracking=True, copy=False,
        domain="[('board', '=', 'claim')]")

    def _board_name(self):
        return "claim"

    @api.depends("state")
    def _compute_board_column_id(self):
        self._board_compute_columns()

    def write(self, vals):
        col = self._board_split_vals(vals)
        if col and "state" not in vals:
            moving = self.filtered(lambda c: c.state not in col._states())
            if moving:
                # mismas reglas que al arrastrar en el portal (autorizar pide datos, documentos se generan…)
                moving.insurance_board_move(col.state)
            return super().write(vals)
        return super().write(vals)


class InsurancePolicyEmissionColumns(models.Model):
    _name = "insurance.policy"
    _inherit = ["insurance.policy", "insurance.board.column.mixin"]

    _board_state_field = "emission_stage"
    _board_column_field = "emission_column_id"

    emission_column_id = fields.Many2one(
        "insurance.board.column", string="Etapa de emisión", compute="_compute_emission_column_id", store=True,
        readonly=False, index=True, group_expand="_board_group_expand", copy=False,
        domain="[('board', '=', 'emission')]")

    def _board_name(self):
        return "emission"

    @api.depends("emission_stage")
    def _compute_emission_column_id(self):
        self._board_compute_columns()

    def write(self, vals):
        col = self._board_split_vals(vals)
        if col and "emission_stage" not in vals:
            moving = self.filtered(lambda p: p.emission_stage not in col._states())
            if moving:
                super(InsurancePolicyEmissionColumns, moving).write(dict(vals, emission_stage=col.state))
            rest = self - moving
            if rest:
                super(InsurancePolicyEmissionColumns, rest).write(vals)
            return True
        return super().write(vals)
