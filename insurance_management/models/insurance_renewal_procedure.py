from odoo import _, api, fields, models
from odoo.fields import Domain

OPEN_PROCEDURE = [("state", "not in", ("done", "cancelled"))]


class InsurancePolicyOpenProcedure(models.Model):
    """Trámites abiertos de una póliza: se ven en Renovaciones/Aniversarios (portal) y en la póliza (plataforma)."""

    _inherit = "insurance.policy"

    has_open_procedure = fields.Boolean(
        string="Con trámite abierto", compute="_compute_open_procedure", search="_search_has_open_procedure")
    open_procedure_label = fields.Char(string="Trámite en proceso", compute="_compute_open_procedure")

    def _open_procedure_domain(self):
        names = [n for n in self.mapped("name") if n]
        domain = [("policy_id", "in", self.ids)]
        if names:
            domain = Domain.OR([domain, [("policy_id", "=", False), ("policy_number", "in", names)]])
        return Domain.AND([OPEN_PROCEDURE, domain])

    def open_procedures_map(self):
        """{policy_id: [trámites abiertos]} — ligados por póliza o por el número de póliza escrito a mano."""
        result = {p.id: self.env["insurance.procedure"] for p in self}
        if not self:
            return result
        by_name = {}
        for policy in self:
            if policy.name:
                by_name.setdefault(policy.name, []).append(policy.id)
        procs = self.env["insurance.procedure"].sudo().search(self._open_procedure_domain(), order="date_start desc, id desc")
        for proc in procs:
            targets = [proc.policy_id.id] if proc.policy_id else by_name.get(proc.policy_number, [])
            for pid in targets:
                if pid in result:
                    result[pid] |= proc
        return result

    @staticmethod
    def _procedure_stage(proc):
        column = getattr(proc, "board_column_id", False)
        return column.name if column else dict(proc._fields["state"]._description_selection(proc.env)).get(proc.state, "")

    def _compute_open_procedure(self):
        real = self.filtered("id")
        mapping = real.open_procedures_map() if real else {}
        for policy in self:
            procs = mapping.get(policy.id) or self.env["insurance.procedure"]
            policy.has_open_procedure = bool(procs)
            policy.open_procedure_label = " · ".join(
                "%s (%s)" % (p.display_type_name or p.type_id.name, self._procedure_stage(p)) for p in procs[:3]) or False

    def _search_has_open_procedure(self, operator, value):
        procs = self.env["insurance.procedure"].sudo().search(OPEN_PROCEDURE)
        ids = set(procs.mapped("policy_id").ids)
        numbers = [n for n in procs.filtered(lambda p: not p.policy_id).mapped("policy_number") if n]
        if numbers:
            ids |= set(self.sudo().search([("name", "in", numbers)]).ids)
        positive = (operator == "=" and value) or (operator == "!=" and not value)
        return [("id", "in" if positive else "not in", list(ids))]


class InsuranceTeamPortalRenewalProcedure(models.AbstractModel):
    _inherit = "insurance.team.portal"

    @api.model
    def followup_procedures(self, policies):
        """Trámites abiertos por póliza para las tarjetas de Renovaciones y Aniversarios."""
        policies = self.env["insurance.policy"].sudo().browse([p.id for p in policies])
        mapping = policies.open_procedures_map()
        Policy = self.env["insurance.policy"]
        return {pid: [{"id": p.id, "name": p.display_type_name or p.type_id.name, "folio": p.name,
                       "stage": Policy._procedure_stage(p)} for p in procs] for pid, procs in mapping.items()}
