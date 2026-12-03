# -*- coding: utf-8 -*-
"""Empresas / despachos de agentes (por ejemplo «RP Asesores México»).

Los integrantes de una misma empresa ven en el portal todos los registros de sus compañeros
(botón con el nombre de la empresa junto a «Lo mío»). Lo de otras empresas no lo ven, salvo quien
tenga «Ve los asuntos de todo el equipo» (supervisión general).
"""

from odoo import api, fields, models


class InsuranceAgency(models.Model):
    _name = "insurance.agency"
    _description = "Empresa / despacho de agentes"
    _order = "name"

    name = fields.Char(string="Empresa", required=True)
    active = fields.Boolean(default=True)
    share_records = fields.Boolean(
        string="Comparten registros", default=True,
        help="Activo: cada integrante ve en el portal los trámites, siniestros, prospectos, emisiones y cartera "
             "de todos sus compañeros de la empresa.")
    member_ids = fields.One2many("res.users", "ins_agency_id", string="Integrantes",
                                 context={"active_test": False})
    member_count = fields.Integer(string="N.º de integrantes", compute="_compute_member_count")
    note = fields.Text(string="Notas")

    _name_unique = models.Constraint("UNIQUE(name)", "Ya existe una empresa con ese nombre.")

    @api.depends("member_ids")
    def _compute_member_count(self):
        for agency in self:
            agency.member_count = len(agency.member_ids)


class ResUsers(models.Model):
    _inherit = "res.users"

    ins_agency_id = fields.Many2one(
        "insurance.agency", string="Empresa / despacho", index=True, ondelete="set null",
        help="Las personas de la misma empresa ven en el portal los registros de todos sus compañeros.")


class InsuranceAgent(models.Model):
    _inherit = "insurance.agent"

    agency_id = fields.Many2one(related="user_id.ins_agency_id", readonly=False, string="Empresa / despacho")
